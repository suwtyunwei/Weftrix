"""官方 DSH Web GUI 托管。

平台底层基于 dsh。市场插件通常以 dsh.bundle + dsh.client 声明：组合包把 patch 层
合入 cordis 配置，dsh.client 把浏览器端代码注入 DSH 官方 Web GUI（如
@linxin666/dsh-web-all）。这类扩展只能在官方 Web GUI 中渲染，因此本模块用子进程
托管 `dsh web`，完整保留官方加载机制（profile 组合包 → cordis patch → 客户端注入），
并解析启动时打印的带 token 访问地址，供平台内直接打开与重启。
"""
from __future__ import annotations

import asyncio
import os
import re
import socket
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import settings
from . import dsh_capabilities
from .plugin_market import enabled_bundles, installed_plugins

_PROFILE = "web"
_START_TIMEOUT = 90.0
# dsh web 启动完成后会打印形如 http(s)://127.0.0.1:3080/?token=xxxx 的访问地址
_URL_RE = re.compile(
    r"https?://(\d{1,3}(?:\.\d{1,3}){3}):(\d{2,5})/?\?token=([A-Za-z0-9_-]+)"
)

_state: dict[str, Any] = {
    "process": None,
    "launch": None,
    "port": None,
    "url": None,
    "started_at": None,
    "log_offset": 0,
    "error": None,
}
_lock = asyncio.Lock()


def _log_path() -> Path:
    return settings.dsh_home / "logs" / "web-gui.log"


def _tail(lines: int = 30) -> str:
    try:
        text = _log_path().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def _read_since(offset: int) -> tuple[str, int]:
    """读取日志中 offset 之后的新增内容（避免命中历史启动的旧 token）。"""
    try:
        size = _log_path().stat().st_size
    except OSError:
        return "", offset
    if size <= offset:
        return "", offset
    with _log_path().open("rb") as handle:
        handle.seek(offset)
        return handle.read(size - offset).decode("utf-8", "replace"), size


def _port_free(port: int) -> bool:
    # 不能设置 SO_REUSEADDR：Windows 上会允许绑定已被占用的端口，导致误判为空闲
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def pick_port(preferred: int) -> int:
    """优先使用指定端口；被占用时向后顺延（最多 20 个），全占用则交给系统分配。"""
    for candidate in range(max(1, preferred), min(65535, preferred + 20) + 1):
        if _port_free(candidate):
            return candidate
    return 0


def _process() -> subprocess.Popen[bytes] | None:
    proc = _state.get("process")
    if proc is not None and proc.poll() is None:
        return proc
    return None


def _close_launch() -> None:
    handle = _state.get("launch")
    if handle is not None:
        try:
            handle.close()
        except OSError:
            pass
    _state["launch"] = None


def status() -> dict[str, Any]:
    """当前官方 Web GUI 运行状态；未启动时也返回完整结构，便于前端渲染。"""
    proc = _state.get("process")
    running = proc is not None and proc.poll() is None
    if proc is not None and proc.returncode is not None:
        # 运行期间自行退出（崩溃/被外部终止）：记录一次错误并清理句柄
        if not _state.get("error"):
            _state["error"] = f"DSH Web GUI 进程已退出（退出码 {proc.returncode}），请查看运行日志"
        _state["process"] = None
        _state["url"] = None
        _state["port"] = None
        _state["started_at"] = None
    started = _state.get("started_at")
    return {
        "running": running,
        "starting": running and not _state.get("url"),
        "port": _state.get("port"),
        "url": _state.get("url") or "",
        "pid": proc.pid if running else None,
        "started_at": started,
        "uptime_s": int(time.time() - started) if running and started else 0,
        "error": _state.get("error"),
        "log_tail": _tail(),
        "profile": _PROFILE,
        "default_port": settings.dsh_web_gui_port,
        "dsh_home": str(settings.dsh_home),
        "plugins": installed_plugins(),
        "bundles": enabled_bundles(),
    }


def _terminate_tree_sync(proc: subprocess.Popen[bytes]) -> None:
    """终止 dsh web 进程树（Windows 下 dsh 经 cmd.exe 启动，需要 taskkill /T）。"""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        else:
            proc.terminate()
    except (ProcessLookupError, OSError, subprocess.SubprocessError):
        pass


async def _stop_locked() -> None:
    # 托管进程为同步 Popen：uvicorn 在 Windows 默认 SelectorEventLoop 不支持
    # asyncio 子进程；Popen 创建本身非阻塞，等待经 to_thread 卸载到线程池
    proc = _state.get("process")
    if proc is not None:
        if proc.poll() is None:
            await asyncio.to_thread(_terminate_tree_sync, proc)
        try:
            await asyncio.to_thread(proc.wait, 5)
        except subprocess.TimeoutExpired:
            pass
    _close_launch()
    _state.update({"process": None, "port": None, "url": None, "started_at": None})


async def start(port: int | None = None, *, restart: bool = False) -> dict[str, Any]:
    """启动（或重启）官方 DSH Web GUI，返回含带 token 访问地址的状态。"""
    async with _lock:
        if _process() is not None and not restart:
            return status()
        if _process() is not None:
            await _stop_locked()

        _state["error"] = None
        _state["url"] = None
        target = pick_port(port or settings.dsh_web_gui_port)
        log_path = _log_path()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        settings.workspace.mkdir(parents=True, exist_ok=True)

        handle = log_path.open("ab")
        handle.write(
            f"\n=== {datetime.now().isoformat(timespec='seconds')} start dsh web --port {target} ===\n".encode()
        )
        handle.flush()
        _state["log_offset"] = log_path.stat().st_size

        argv = dsh_capabilities.cli_argv(
            ["web", "--host", "127.0.0.1", "--port", str(target), "--no-open"]
        )
        env = {**os.environ, "DSH_HOME": str(settings.dsh_home), "NO_COLOR": "1", "CI": "1"}
        try:
            process = subprocess.Popen(
                argv,
                cwd=str(settings.workspace),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=handle,
                stderr=subprocess.STDOUT,
            )
        except OSError as exc:
            handle.close()
            _state["error"] = f"启动 dsh web 失败：{exc}"
            return status()

        _state.update(
            {
                "process": process,
                "launch": handle,
                "started_at": time.time(),
                "port": target or None,
            }
        )

        deadline = time.time() + _START_TIMEOUT
        while time.time() < deadline:
            if process.poll() is not None:
                _state["error"] = f"dsh web 启动失败（退出码 {process.returncode}），请查看运行日志"
                _close_launch()
                _state["process"] = None
                return status()
            chunk, offset = _read_since(int(_state.get("log_offset") or 0))
            _state["log_offset"] = offset
            match = _URL_RE.search(chunk)
            if match:
                _state["port"] = int(match.group(2))
                _state["url"] = f"http://127.0.0.1:{match.group(2)}/?token={match.group(3)}"
                return status()
            await asyncio.sleep(0.2)

        _state["error"] = f"dsh web 启动超时（{int(_START_TIMEOUT)}s），请查看运行日志"
        await _stop_locked()
        return status()


async def stop() -> dict[str, Any]:
    """停止官方 Web GUI（保留最近一次错误信息，便于排查）。"""
    async with _lock:
        await _stop_locked()
        return status()


async def shutdown() -> None:
    """平台退出时清理托管的 Web GUI 子进程。"""
    try:
        async with _lock:
            await _stop_locked()
    except Exception:  # 退出阶段尽力而为，不阻断应用关闭
        pass
