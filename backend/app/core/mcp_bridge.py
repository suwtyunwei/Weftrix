"""平台内置工具 → MCP 桥接服务器。

dsh SDK 运行时只接受 Cordis 插件或 MCP Server 提供的工具，本模块把平台注册表
中的内置工具（fs / office / ssh / shell）、Preset 启用的声明式插件工具、
以及 ask_user 交互工具，以 stdio MCP Server 的形式注册进 dsh profile，
让 SDK 模式与本地运行时拥有完全一致的工具能力。

- 平台侧：``bridge_patch()`` 生成 dsh-mcp-client 的 patch 配置，
  ``write_manifest()`` 把本次运行的上下文与工具规格写入清单文件；
- 子进程侧：``python -m app.core.mcp_bridge --manifest <清单>`` 启动本模块，
  按清单动态注册工具；每次工具调用都重新读取清单，因此复用的进程
  也能拿到最新的权限预设 / 工作区 / 插件工具集。
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import secrets
import sys
from pathlib import Path
from typing import Any

# 注意：这里刻意不在模块顶层导入 app.config —— 子进程（stdio 服务器）每次 harness
# 冷启动都会被拉起，导入 pydantic-settings 会多花约 0.5s，直接加在首条消息延迟上。
# 需要配置时在函数内按需导入。

# 注册进 dsh 的 MCP 服务器名（工具全名保持不变：fs__xxx / plugin__xxx__yyy）
BRIDGE_SERVER_NAME = "aiops-platform-tools"
# 桥接服务器工具调用超时：ask_user 最长等待用户 5 分钟，留出余量
_BRIDGE_TOOL_TIMEOUT_MS = 330_000
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# 每次平台启动生成一次性凭证：桥接子进程回调内部接口时校验，避免暴露未鉴权入口
_BRIDGE_TOKEN = secrets.token_urlsafe(24)


def bridge_token() -> str:
    return _BRIDGE_TOKEN


# ---------------------------------------------------------------- 平台侧：清单与 patch
def bridge_enabled(context: Any) -> bool:
    """纯对话（chat）模式不下发任何工具，无需启动桥接服务器。"""
    return (getattr(context, "mode", "agent") or "agent") != "chat"


def tool_specs(context: Any) -> list[dict[str, Any]]:
    """收集需要桥接的工具规格（OpenAI tools 格式，去掉外层 type/function）。"""
    from .local_runtime import ASK_USER_TOOL_SPEC
    from .tool_registry import all_builtin_specs

    raw: list[dict[str, Any]]
    assembled = getattr(context, "builtin_tool_specs", None)
    if assembled is None:
        raw = [*all_builtin_specs(), ASK_USER_TOOL_SPEC]
    else:
        # AIOPS_TOOL_PLUGIN_GATE=on：只下发按 Preset 启用的内置工具插件对应的工具
        raw = list(assembled)
    raw.extend(context.plugin_tools)

    specs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        fn = item.get("function") if isinstance(item, dict) else None
        if not isinstance(fn, dict):
            continue
        name = str(fn.get("name") or "")
        if not name or name in seen or not _NAME_RE.match(name):
            continue
        seen.add(name)
        specs.append(
            {
                "name": name,
                "description": str(fn.get("description") or name),
                "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
            }
        )
    return specs


def bridge_signature(context: Any) -> str:
    """工具集指纹：工具规格变化时必须重建 harness 进程（MCP 工具只在启动时注册）。"""
    payload = json.dumps(tool_specs(context), ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def manifest_path(session_id: str, context: Any) -> Path:
    """清单文件路径：按（会话 × 工具集）隔离，互不覆盖。"""
    from ..config import settings

    digest = hashlib.sha1(f"{session_id}\0{bridge_signature(context)}".encode()).hexdigest()[:16]
    return settings.data_dir / "bridge" / f"{digest}.json"


def write_manifest(context: Any, session_id: str) -> Path:
    """写入本次运行上下文（权限 / 工作区 / 平台地址 / 工具规格）。"""
    from ..config import settings

    path = manifest_path(session_id, context)
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "session_id": session_id,
        "access_mode": getattr(context, "access_mode", "workspace") or "workspace",
        "user_id": getattr(context, "user_id", "") or "",
        "public_agent_id": getattr(context, "public_agent_id", None),
        "public_agent_token": getattr(context, "public_agent_token", "") or "",
        "workspace_dir": getattr(context, "workspace_dir", None),
        "kb_dataset_id": getattr(context, "kb_dataset_id", None),
        "kb_dataset_name": getattr(context, "kb_dataset_name", None),
        "platform_url": settings.platform_base_url,
        "bridge_token": _BRIDGE_TOKEN,
        "web_search": bool(getattr(context, "web_search", False)),
        # 本轮是否允许复用历史查询结果（用户要求最新 / 实时数据时为 False）
        "reuse_tool_results": bool(getattr(context, "reuse_tool_results", True)),
        "tools": tool_specs(context),
    }
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{secrets.token_hex(3)}.tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


def bridge_patch(context: Any, session_id: str) -> dict[str, Any]:
    """生成 dsh-mcp-client 的 patch 条目（insert 语义，与 mcp_registry 保持一致）。"""
    from ..config import BASE_DIR

    manifest = write_manifest(context, session_id)
    return {
        "insert": [
            {
                "id": "mcp-aiops-platform-tools",
                "name": "@deepseek-ai/dsh-mcp-client",
                "config": {
                    "serverName": BRIDGE_SERVER_NAME,
                    "transport": "stdio",
                    "toolCallTimeoutMs": _BRIDGE_TOOL_TIMEOUT_MS,
                    "failOnStartupError": False,
                    # cwd 必须是 backend/，否则 -m app.core.mcp_bridge 无法解析 app 包
                    "command": sys.executable,
                    "args": ["-m", "app.core.mcp_bridge", "--manifest", str(manifest)],
                    "cwd": str(BASE_DIR),
                    # dsh 只透传非凭据形状的父进程环境，且子进程未必能解析到用户级
                    # site-packages；显式补齐依赖搜索路径，避免 ModuleNotFoundError
                    "env": _bridge_env(),
                },
            }
        ]
    }


def _bridge_env() -> dict[str, str]:
    """桥接子进程的显式环境：依赖搜索路径 + UTF-8 标准流。"""
    import site

    paths: list[str] = list(sys.path)
    for getter in (site.getsitepackages, lambda: [site.getusersitepackages()]):
        try:
            paths.extend(getter())
        except Exception:  # noqa: BLE001 - 取不到就靠 sys.path 兜底
            continue
    seen = list(dict.fromkeys(p for p in paths if p and os.path.isdir(p)))
    return {
        "PYTHONPATH": os.pathsep.join(seen),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }


# ---------------------------------------------------------------- 子进程侧：工具执行
_manifest_file: Path | None = None


def _load_manifest() -> dict[str, Any]:
    """每次调用重新读取清单，保证权限 / 工作区与平台最新状态一致。"""
    if _manifest_file is None:
        raise RuntimeError("桥接服务器缺少 --manifest 参数")
    try:
        return json.loads(_manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"桥接清单不可读：{exc}") from exc


async def _execute(name: str, arguments: dict[str, Any]) -> str:
    """按工具名分发：ask_user → 插件工具 → 注册表内置工具。"""
    from .tool_registry import access_deny_reason, execute_builtin

    ctx = _load_manifest()
    access_mode = str(ctx.get("access_mode") or "workspace")

    # 桥接子进程与父进程不在同一上下文：按清单恢复公开下载凭证
    from . import workspace_tools

    if ctx.get("public_agent_id") and ctx.get("public_agent_token"):
        workspace_tools.set_public_download(
            str(ctx["public_agent_id"]), str(ctx["public_agent_token"])
        )
    else:
        workspace_tools.clear_public_download()

    if name == "ask_user":
        return await _ask_user(ctx, arguments)

    denied = access_deny_reason(name, access_mode)
    if denied:
        raise PermissionError(denied)

    if name.startswith("plugin__"):
        return await _plugin_tool(name, arguments, ctx)

    # 机制层去重：同一会话、相同工具、相同参数且已成功返回时直接复用，
    # 避免 SDK 模式下模型重复调用内置查询工具（文档读取 / 平台查询等）。
    session_id = str(ctx.get("session_id") or "")
    reuse_ok = bool(ctx.get("reuse_tool_results", True))
    from . import session_context

    reusable = reuse_ok and session_context.reusable_tool(name)
    if reusable:
        from ..database import SessionLocal

        cached = session_context.lookup_tool_result(
            session_id, name, arguments, SessionLocal
        )
        if cached is not None:
            return (
                f"{cached}\n\n"
                "（以上为本会话已完成的结果，平台已直接复用，未重复调用工具。）"
            )

    result = await execute_builtin(
        name,
        arguments,
        access_mode=access_mode,
        session_id=ctx.get("session_id"),
        workspace_dir=ctx.get("workspace_dir"),
        web_search=bool(ctx.get("web_search", False)),
    )
    if reusable:
        session_context.record_tool_result(session_id, name, arguments, result)
    return result


async def _plugin_tool(name: str, arguments: dict[str, Any], ctx: dict[str, Any]) -> str:
    """执行 Preset 启用的声明式插件工具（与本地运行时同一实现）。"""
    from ..database import SessionLocal
    from ..models import Plugin
    from .plugins import execute_plugin_tool, parse_tool_full_name

    key, tool_name = parse_tool_full_name(name)
    with SessionLocal() as db:
        plugin = db.query(Plugin).filter(Plugin.key == key, Plugin.enabled.is_(True)).first()
        if plugin is None:
            raise RuntimeError(f"插件不存在或未启用: {key}")
        return await execute_plugin_tool(
            plugin,
            tool_name,
            arguments,
            kb_dataset_id=ctx.get("kb_dataset_id"),
            kb_dataset_name=ctx.get("kb_dataset_name"),
            user_id=str(ctx.get("user_id") or ""),
        )


async def _ask_user(ctx: dict[str, Any], arguments: dict[str, Any]) -> str:
    """回调平台内部接口，把提问卡片推到当前运行的前端并等待回答。"""
    import httpx

    question = str(arguments.get("question") or "").strip()
    if not question:
        raise ValueError("ask_user 缺少 question 参数")
    raw = arguments.get("suggestions")
    suggestions = (
        [str(s).strip() for s in raw if str(s).strip()][:6] if isinstance(raw, list) else []
    )
    base_url = str(ctx.get("platform_url") or "")
    if not base_url:
        from ..config import settings

        base_url = settings.platform_base_url
    url = base_url.rstrip("/") + "/api/chat/internal/ask"
    payload = {
        "session_id": ctx.get("session_id"),
        "question": question,
        "title": str(arguments.get("title") or "").strip(),
        "placeholder": str(arguments.get("placeholder") or "").strip(),
        "suggestions": suggestions,
    }
    async with httpx.AsyncClient(timeout=320) as client:
        resp = await client.post(
            url,
            json=payload,
            headers={"X-Bridge-Token": str(ctx.get("bridge_token") or "")},
        )
    if resp.status_code != 200:
        raise RuntimeError(f"向用户提问失败（HTTP {resp.status_code}）：{resp.text[:200]}")

    data = resp.json()
    if data.get("timed_out"):
        return "用户未在规定时间内回答该问题。请先说明还缺哪些信息，不要猜测。"
    answer = str(data.get("answer") or "").strip()
    if not answer:
        return "用户跳过了该问题（未提供信息）。请不要猜测，直接说明需要用户补充哪些信息。"
    return f"用户回答：{answer}"


def _make_fn(name: str):
    """按工具名生成执行函数（保留给外部调用方复用）。"""

    async def _call(**kwargs: Any) -> str:
        return await _execute(name, kwargs)

    _call.__name__ = f"tool_{name}"
    _call.__doc__ = f"平台工具 {name}"
    return _call


def _tool_list(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "name": str(spec.get("name") or ""),
            "description": str(spec.get("description") or spec.get("name") or ""),
            "inputSchema": spec.get("parameters") or {"type": "object", "properties": {}},
        }
        for spec in manifest.get("tools") or []
        if spec.get("name")
    ]


async def _serve_stdio(manifest: dict[str, Any]) -> None:
    """最小 MCP stdio 服务器（JSON-RPC 行协议）。

    只实现 tools 能力，不引入 fastmcp/pydantic 的启动开销：
    桥接进程会在每个 harness 冷启动时被拉起，这里每省 1s 都会直接体现在
    用户第一条消息的等待时间上（实测 fastmcp 版启动约 3.7s，本实现约 0.2s）。
    """
    tools = _tool_list(manifest)
    write = sys.stdout.write

    def reply(payload: dict[str, Any]) -> None:
        write(json.dumps(payload, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    while True:
        line = await asyncio.to_thread(sys.stdin.readline)
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        msg_id = message.get("id")
        method = str(message.get("method") or "")
        if msg_id is None:  # 通知（initialized / cancelled …）无需回复
            continue

        if method == "initialize":
            params = message.get("params") or {}
            reply(
                {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "protocolVersion": params.get("protocolVersion") or "2024-11-05",
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": BRIDGE_SERVER_NAME, "version": "1.0.0"},
                    },
                }
            )
        elif method == "tools/list":
            reply({"jsonrpc": "2.0", "id": msg_id, "result": {"tools": tools}})
        elif method == "tools/call":
            params = message.get("params") or {}
            name = str(params.get("name") or "")
            arguments = params.get("arguments")
            try:
                text = await _execute(name, arguments if isinstance(arguments, dict) else {})
                result = {
                    "content": [{"type": "text", "text": str(text)}],
                    "isError": False,
                }
            except Exception as exc:  # noqa: BLE001 - 工具错误需原样回传给模型
                import traceback

                traceback.print_exc(file=sys.stderr)
                result = {
                    "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                    "isError": True,
                }
            reply({"jsonrpc": "2.0", "id": msg_id, "result": result})
        elif method == "ping":
            reply({"jsonrpc": "2.0", "id": msg_id, "result": {}})
        else:
            reply(
                {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"method not found: {method}"},
                }
            )


def main(argv: list[str] | None = None) -> None:
    global _manifest_file
    parser = argparse.ArgumentParser(description="平台内置工具 MCP 桥接服务器")
    parser.add_argument("--manifest", required=True, help="平台写入的工具清单 JSON 路径")
    args = parser.parse_args(argv)

    # MCP stdio 协议固定使用 UTF-8；Windows 下管道默认走 ANSI 代码页（gbk），
    # 不显式重置会让工具描述里的中文编成非法 UTF-8，客户端解析失败后一直等待响应。
    for stream in (sys.stdin, sys.stdout):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    _manifest_file = Path(args.manifest).resolve()
    asyncio.run(_serve_stdio(_load_manifest()))


if __name__ == "__main__":
    main()
