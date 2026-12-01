"""远程主机 SSH 工具：登录目标主机并执行命令。

安全约束：
- 仅 full 权限预设允许执行任意命令；
- readonly / workspace 预设只允许只读类命令（df / du / ls / cat 等），
  命中写操作或重定向时直接拒绝，并提示切换权限预设；
- 输出长度与执行时长均有上限，避免拖垮运行。
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

_MAX_OUTPUT_CHARS = 8000
_MAX_TIMEOUT = 60
_DEFAULT_TIMEOUT = 20

# 只读命令白名单：只校验每段管道命令的首个可执行名
_READONLY_COMMANDS = {
    "df", "du", "ls", "cat", "head", "tail", "less", "more", "wc", "grep", "awk", "sed",
    "free", "uptime", "uname", "hostname", "whoami", "id", "date", "nproc", "lscpu",
    "lsblk", "mount", "vmstat", "iostat", "mpstat", "sar", "ps", "top", "netstat", "ss",
    "ip", "ifconfig", "route", "ping", "nslookup", "dig", "systemctl", "journalctl",
    "docker", "podman", "kubectl", "nvidia-smi", "dmesg", "echo", "sort", "uniq", "cut",
    "tr", "column", "findmnt", "blkid", "stat", "file", "which", "type", "env", "printenv",
    "getconf", "lsof", "pidof", "pgrep",
}
# 明显破坏性片段：任何预设下只读模式都拒绝
_UNSAFE_FRAGMENTS = (
    "rm ", "rmdir", "mkfs", "dd ", "shutdown", "reboot", "halt", "poweroff", "init 0",
    ">", "tee ", "chmod", "chown", "useradd", "userdel", "passwd", "crontab -r",
    "apt ", "apt-get", "yum ", "dnf ", "pip install", "systemctl restart",
    "systemctl stop", "systemctl disable", "kill ", "pkill", "killall", "truncate",
)

SSH_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "ssh__exec",
            "description": (
                "登录远程 Linux 主机并执行一条命令，返回退出码、stdout 与 stderr。"
                "用户提供主机地址、用户名、密码或密钥，并要求查看服务器状态、排查问题、"
                "查询磁盘/内存/进程等信息时使用。"
                "只读权限预设下仅允许 df / du / ls / cat / free / ps 等只读命令。"
                "禁止编造执行结果，必须如实返回工具输出。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "host": {"type": "string", "description": "目标主机 IP 或域名"},
                    "username": {"type": "string", "description": "登录用户名"},
                    "password": {"type": "string", "description": "登录密码（密码认证时必填）"},
                    "port": {"type": "integer", "description": "SSH 端口，默认 22"},
                    "command": {"type": "string", "description": "要在远程主机执行的命令，例如 df -h"},
                    "timeout": {
                        "type": "integer",
                        "description": f"命令执行超时秒数，默认 {_DEFAULT_TIMEOUT}，最大 {_MAX_TIMEOUT}",
                    },
                },
                "required": ["host", "username", "command"],
            },
        },
    }
]


def _checked_deny_reason(command: str, access_mode: str) -> str | None:
    """按权限预设校验命令：full 放行，其余仅允许只读命令。"""
    mode = (access_mode or "workspace").lower()
    if mode == "full":
        return None
    lowered = command.lower()
    for frag in _UNSAFE_FRAGMENTS:
        if frag in lowered:
            return (
                f"无权限：命令包含高危片段「{frag.strip()}」，当前权限预设不允许执行。"
                "请在输入框下方把权限预设切换为「完全访问」后重试。"
            )
    # 管道拆分后逐段校验首个命令
    for segment in re.split(r"\||&&|;", command):
        token = segment.strip().split(" ")[0].strip()
        if not token:
            continue
        if token not in _READONLY_COMMANDS:
            return (
                f"无权限：命令「{token}」不在只读白名单内，当前权限预设不允许执行。"
                "请在输入框下方把权限预设切换为「完全访问」后重试。"
            )
    return None


def _ssh_exec_sync(
    host: str,
    username: str,
    password: str,
    port: int,
    command: str,
    timeout: int,
) -> str:
    import paramiko

    client = paramiko.SSHClient()
    client.load_system_host_keys()
    # 安全：默认拒绝未知主机密钥，避免 MITM 攻击（不再静默接受新主机的密钥）。
    # 首次连接目标主机时，请先手动登录一次以将主机密钥写入 known_hosts。
    client.set_missing_host_key_policy(paramiko.RejectPolicy())
    started = time.monotonic()
    try:
        client.connect(
            hostname=host,
            port=port,
            username=username,
            password=password or None,
            timeout=10,
            banner_timeout=15,
            auth_timeout=15,
        )
        _stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        code = stdout.channel.recv_exit_status()
    finally:
        client.close()
    elapsed = time.monotonic() - started

    def clip(text: str) -> str:
        text = text.rstrip()
        if len(text) > _MAX_OUTPUT_CHARS:
            return text[:_MAX_OUTPUT_CHARS] + f"\n…（输出过长已截断，原文 {len(text)} 字符）"
        return text

    parts = [
        f"主机 {username}@{host}:{port}",
        f"命令：{command}",
        f"退出码：{code}｜耗时 {elapsed:.1f}s",
    ]
    if out.strip():
        parts.append(f"stdout:\n{clip(out)}")
    if err.strip():
        parts.append(f"stderr:\n{clip(err)}")
    if not out.strip() and not err.strip():
        parts.append("（无输出）")
    return "\n".join(parts)


async def execute_ssh_tool(
    name: str, args: dict[str, Any], *, access_mode: str = "workspace"
) -> str:
    """执行 SSH 工具。"""
    if name != "ssh__exec":
        raise ValueError(f"未知的 SSH 工具: {name}")

    host = str(args.get("host") or "").strip()
    username = str(args.get("username") or "").strip()
    command = str(args.get("command") or "").strip()
    password = str(args.get("password") or "")
    if not host or not username or not command:
        raise ValueError("ssh__exec 需要 host、username、command 三个参数")

    denied = _checked_deny_reason(command, access_mode)
    if denied:
        raise PermissionError(denied)

    try:
        port = int(args.get("port") or 22)
    except (TypeError, ValueError):
        port = 22
    try:
        timeout = min(max(int(args.get("timeout") or _DEFAULT_TIMEOUT), 5), _MAX_TIMEOUT)
    except (TypeError, ValueError):
        timeout = _DEFAULT_TIMEOUT

    try:
        return await asyncio.to_thread(
            _ssh_exec_sync, host, username, password, port, command, timeout
        )
    except Exception as exc:  # noqa: BLE001 - 统一转成可读错误，明确拒绝原因
        # 安全：主机密钥校验失败（未知主机）必须明确报错，绝不静默接受。
        if "host key" in str(exc).lower() or "StrictHostKeyChecking" in str(exc):
            raise ValueError(
                f"无法校验主机 {host} 的密钥（出于安全默认拒绝未知主机）。"
                "请先以相同用户手动 SSH 登录该主机，将主机密钥加入 known_hosts 后重试。"
            ) from exc
        raise
