"""本地 Shell 工具：在平台运行机器上执行命令。

跨平台设计：
- Windows：优先 PowerShell（pwsh），fallback 到 cmd.exe
- macOS / Linux：bash

安全约束：
- readonly 预设只允许只读/查询类命令；
- workspace / full 预设允许任意命令；
- 输出长度、执行时长均有上限，避免拖垮运行。
"""

from __future__ import annotations

import asyncio
import locale
import os
import re
import subprocess
import sys
import time
from typing import Any

_MAX_OUTPUT_CHARS = 12000
_MAX_TIMEOUT = 90
_DEFAULT_TIMEOUT = 30

# 只读命令白名单（跨平台覆盖，Windows 命令别名和类 Unix 命令都考虑进去）
_READONLY_COMMANDS = {
    # 网络探测
    "curl", "curl.exe", "wget", "ping", "ping.exe", "curl.exe",
    "nslookup", "nslookup.exe", "dig", "host", "traceroute", "tracert", "tracert.exe", "pathping",
    "netstat", "netstat.exe", "ss", "ip", "ifconfig", "route", "route.exe", "arp",
    # HTTP / API 检查
    "Invoke-WebRequest", "Invoke-RestMethod", "curl.exe", "Test-NetConnection", "portqry",
    # 系统信息
    "uname", "whoami", "hostname", "hostname.exe", "id", "date", "time", "uptime",
    "w", "finger", "stat", "file", "which", "where", "where.exe", "type", "type.exe",
    # 资源监控
    "free", "vmstat", "iostat", "mpstat", "sar", "top", "htop", "ps", "ps.exe",
    "tasklist", "tasklist.exe", "wmic", "systeminfo", "systeminfo.exe",
    "lscpu", "lsblk", "df", "du", "mount", "env", "printenv", "set", "set.exe",
    "nvidia-smi", "dmesg", "lsof", "pidof", "pgrep", "pstree",
    # 文件/目录浏览
    "ls", "ls.exe", "dir", "dir.exe", "cat", "more", "head", "tail", "less",
    "wc", "grep", "awk", "sed", "sort", "uniq", "cut", "tr", "column", "find",
    "tree", "ls -la",
    # 进程/服务（只读子命令）
    "docker ps", "docker images", "docker stats", "docker inspect", "docker logs",
    "kubectl get", "kubectl describe", "kubectl top", "kubectl logs",
    "systemctl status", "systemctl list-", "systemctl show",
    "Get-Process", "Get-Service", "Get-Item", "Get-ChildItem", "Get-NetAdapter",
    # 版本/诊断
    "python --version", "node --version", "npm list", "pip list", "pip show",
    "git status", "git log", "git branch", "git diff", "git remote",
    "java -version", "go version", "rustc --version", "cargo version",
    "docker --version", "kubectl version", "mysql --version", "psql --version",
    # Windows 诊断
    "ipconfig", "ipconfig.exe", "tasklist", "reg query", "wevtutil qe",
}
# 明显破坏性片段：readonly 模式直接拒绝
_UNSAFE_FRAGMENTS = (
    "rm ", "rm -rf", "rmdir", "del ", "erase ", "format ", "mkfs", "dd if=",
    "shutdown", "reboot", "halt", "poweroff", "init 0", "format.exe",
    "taskkill", "taskkill.exe", "Stop-Process", "Stop-Service", "Remove-Item",
    "chmod", "chown", "chmod.exe", "icacls", "attrib +h",
    "useradd", "userdel", "net user", "net user", "net localgroup administrators add",
    "passwd", "adduser",
    "crontab -r", "schtasks /delete",
    "apt install", "apt-get install", "yum install", "dnf install",
    "pip install", "pip uninstall", "npm install", "npm uninstall",
    "gem install", "cargo install",
    "systemctl restart", "systemctl stop", "systemctl disable",
    "docker rm", "docker kill", "docker stop", "docker-compose down",
    "kubectl delete", "kubectl apply", "kubectl create",
    "truncate", "dd if=/dev/zero", "overwrite",
    ">", ">>", "tee -a", "Out-File -Append",
    "Invoke-Expression", "iex", "powershell -enc",
)

SHELL_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "shell__exec",
            "description": (
                "在平台运行机器（本地）上执行一条 Shell 命令，返回退出码、stdout 与 stderr。"
                "支持 Windows PowerShell / cmd 和类 Unix bash。"
                "用户要求执行网络探测（curl / ping / nslookup / tracert）、系统诊断、"
                "版本查询（python/node --version）、进程检查（ps / tasklist）等本地操作时使用。"
                "只读权限预设下仅允许 curl / ping / ls / cat / ps / netstat 等查询类命令。"
                "禁止编造执行结果，必须如实返回工具输出。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的命令，例如 curl -I https://baidu.com"},
                    "timeout": {
                        "type": "integer",
                        "description": f"命令执行超时秒数，默认 {_DEFAULT_TIMEOUT}，最大 {_MAX_TIMEOUT}",
                    },
                    "working_dir": {
                        "type": "string",
                        "description": "命令执行的工作目录（相对路径，默认项目根目录）",
                    },
                },
                "required": ["command"],
            },
        },
    }
]


def _checked_deny_reason(command: str, access_mode: str) -> str | None:
    """按权限预设校验命令：readonly 放行只读类，其余放行。"""
    mode = (access_mode or "workspace").lower()
    if mode in ("full", "workspace"):
        return None
    lowered = command.lower()
    for frag in _UNSAFE_FRAGMENTS:
        if frag in lowered:
            return (
                f"无权限：命令包含高危片段「{frag.strip()}」，当前权限预设（{mode}）不允许执行。"
                "请在输入框下方把权限预设切换为「完全访问」后重试。"
            )
    # 管道/分号拆分逐段校验
    for segment in re.split(r"\||&&|;|\n", command):
        token = segment.strip().split(" ")[0].strip()
        if not token:
            continue
        # 去掉 .exe 后缀方便匹配
        base = token.lower()
        if base.endswith(".exe"):
            base = base[:-4]
        # 尝试直接匹配 or 匹配带斜杠的路径末尾
        candidates = {token, base, f"{base}.exe"}
        if not any(c in _READONLY_COMMANDS or c in {x.lower() for x in _READONLY_COMMANDS} for c in candidates):
            return (
                f"无权限：命令「{token}」不在只读白名单内，当前权限预设（{mode}）不允许执行。"
                "请在输入框下方把权限预设切换为「完全访问」后重试。"
            )
    return None


def _decode_console(raw: bytes) -> str:
    """解码控制台程序输出：按系统 ANSI 代码页优先，UTF-8 模式下也不抛 UnicodeDecodeError。"""
    for encoding in (locale.getpreferredencoding(False), "utf-8", "gbk"):
        if not encoding:
            continue
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _pick_shell() -> tuple[str, list[str]]:
    """选择本地 Shell，返回 (shell_path, args_prefix)。"""
    if sys.platform == "win32":
        # Windows 优先 pwsh（PowerShell 7 跨平台版），fallback 到 Windows PowerShell，最后 cmd
        for candidate in ("pwsh.exe", "powershell.exe"):
            try:
                # 不指定 text=True：where.exe 输出走系统代码页，UTF-8 模式解会直接报错
                result = subprocess.run(
                    ["where.exe", candidate], capture_output=True, timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if result.returncode == 0 and result.stdout.strip():
                    path = _decode_console(result.stdout).strip().splitlines()[0].strip()
                    return path, ["-NoProfile", "-NonInteractive", "-Command"]
            except Exception:
                continue
        # 最终 fallback cmd.exe
        return "cmd.exe", ["/c"]
    else:
        # Unix：优先 bash，fallback sh
        for candidate in ("/bin/bash", "/usr/bin/bash", "/bin/sh"):
            if os.path.exists(candidate):
                return candidate, ["-c"]
        return "sh", ["-c"]


def _shell_exec_sync(
    command: str, timeout: int, working_dir: str | None,
) -> str:
    shell, prefix = _pick_shell()
    cwd = working_dir or os.getcwd()
    started = time.monotonic()
    run_command = command
    if sys.platform == "win32" and os.path.basename(shell).lower() in {"powershell.exe", "pwsh.exe"}:
        # 统一 PowerShell 输出为 UTF-8，父进程按 UTF-8 解码，中文路径/输出不再乱码
        run_command = (
            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
            "$OutputEncoding=[System.Text.Encoding]::UTF8;" + command
        )
    kwargs: dict[str, Any] = {
        "cwd": cwd,
        "capture_output": True,
        "text": True,
        "timeout": timeout,
    }
    if sys.platform == "win32":
        # 隐藏窗口
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        kwargs["encoding"] = "utf-8"
        kwargs["errors"] = "replace"
    else:
        kwargs["encoding"] = "utf-8"
        kwargs["errors"] = "replace"

    try:
        proc = subprocess.run([shell, *prefix, run_command], **kwargs)
        code = proc.returncode
        out = proc.stdout or ""
        err = proc.stderr or ""
    except subprocess.TimeoutExpired:
        elapsed = time.monotonic() - started
        return (
            f"本地 shell 命令超时（{elapsed:.1f}s > {timeout}s）\n"
            f"Shell: {shell}\n命令：{command[:300]}\n"
            f"建议增大 timeout 参数或拆分命令。"
        )
    except FileNotFoundError:
        return f"找不到 shell 可执行文件: {shell}\n命令：{command[:300]}"
    except Exception as exc:
        elapsed = time.monotonic() - started
        return (
            f"本地 shell 执行异常: {type(exc).__name__}: {exc}\n"
            f"Shell: {shell}｜耗时 {elapsed:.1f}s\n命令：{command[:300]}"
        )

    elapsed = time.monotonic() - started

    def clip(text: str) -> str:
        text = text.rstrip()
        if len(text) > _MAX_OUTPUT_CHARS:
            return text[:_MAX_OUTPUT_CHARS] + f"\n…（输出过长已截断，原文 {len(text)} 字符）"
        return text

    parts = [
        f"本地 shell｜Shell: {shell}",
        f"命令：{command[:300]}{'…' if len(command) > 300 else ''}",
        f"退出码：{code}｜耗时 {elapsed:.1f}s｜工作目录：{cwd}",
    ]
    if out.strip():
        parts.append(f"stdout:\n{clip(out)}")
    if err.strip():
        parts.append(f"stderr:\n{clip(err)}")
    if not out.strip() and not err.strip():
        parts.append("（无输出）")
    return "\n".join(parts)


# 联网搜索关闭时的终端出网拦截：与 dsh 侧 web_guard 保持一致，
# 覆盖平台桥接的 shell__exec（本地运行时没有 dsh 原生 pwsh，需要 Python 侧兜底）
_NETWORK_FETCH_RE = re.compile(
    r"""(?:^|[|;&\s("'])(?:curl(?:\.exe)?|wget(?:\.exe)?|invoke-webrequest|"""
    r"""invoke-restmethod|iwr|irm|start-bitstransfer|aria2c|nc|ncat|telnet)\b""",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"""https?://[^\s"'`<>|;)]+""", re.IGNORECASE)
_LOOPBACK_URL_RE = re.compile(
    r"^https?://(?:localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|\[::1\])(?=[:/]|$)",
    re.IGNORECASE,
)

_WEB_OFF_DENY_MESSAGE = (
    "联网搜索未开启：权限策略禁止终端访问外网。"
    "如需联网，请打开输入框下方「联网搜索」开关后重试；"
    "本地文件读写、代码分析与回环地址（localhost）不受影响。"
)


def _network_deny_reason(command: str) -> str | None:
    """联网搜索关闭时，判断命令是否尝试访问外网（回环地址除外）。"""
    urls = list(_URL_RE.finditer(command))
    for match in urls:
        if not _LOOPBACK_URL_RE.match(match.group(0)):
            return f"{_WEB_OFF_DENY_MESSAGE}（检测到外网地址：{match.group(0)}）"
    # 只访问回环地址的 curl / Invoke-WebRequest 用于本地调试，放行
    if urls:
        return None
    if _NETWORK_FETCH_RE.search(command):
        return f"{_WEB_OFF_DENY_MESSAGE}（检测到网络抓取命令）"
    return None


async def execute_shell_tool(
    name: str, args: dict[str, Any], *, access_mode: str = "workspace", web_search: bool = True
) -> str:
    """执行本地 Shell 工具（异步入口）。"""
    if name != "shell__exec":
        raise ValueError(f"未知的 Shell 工具: {name}")

    command = str(args.get("command") or "").strip()
    if not command:
        raise ValueError("shell__exec 需要 command 参数")

    denied = _checked_deny_reason(command, access_mode)
    if denied:
        raise PermissionError(denied)
    if not web_search and (access_mode or "workspace").lower() != "full":
        network_denied = _network_deny_reason(command)
        if network_denied:
            raise PermissionError(network_denied)

    try:
        timeout = min(max(int(args.get("timeout") or _DEFAULT_TIMEOUT), 5), _MAX_TIMEOUT)
    except (TypeError, ValueError):
        timeout = _DEFAULT_TIMEOUT

    working_dir = args.get("working_dir") or None

    return await asyncio.to_thread(
        _shell_exec_sync, command, timeout, working_dir
    )
