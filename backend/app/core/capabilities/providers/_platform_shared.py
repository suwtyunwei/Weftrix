"""平台能力 provider 共享工具与常量。

文件名以下划线开头，``discover()`` 会跳过本模块；仅供 ``platform_*.py`` 复用。
这里只放无副作用的纯工具函数与常量，避免引入业务模块造成循环导入。
"""
from __future__ import annotations

from typing import Any

from ....database import SessionLocal

MAX_RESULT_CHARS = 12_000

__all__ = [
    "EMPTY_PARAMS",
    "MAX_RESULT_CHARS",
    "PLUGIN_AGENT_TEAMS",
    "PLUGIN_CHAT_GUARD",
    "PLUGIN_CONFIG",
    "PLUGIN_CORE",
    "PLUGIN_KB",
    "PLUGIN_OPS",
    "PLUGIN_WEB",
    "SessionLocal",
    "_WORKSPACE_BINARY_SUFFIXES",
    "_WORKSPACE_MAX_READ_BYTES",
    "_blocks_text",
    "_is_admin",
    "_iso",
    "_limit",
    "_params",
    "_requester",
    "_set_int",
    "_workspace_target",
]

PLUGIN_CORE = "platform-core"
PLUGIN_CONFIG = "platform-config"
PLUGIN_OPS = "platform-ops"
PLUGIN_AGENT_TEAMS = "dsh-agent-teams"
PLUGIN_KB = "dsh-knowledge-base"
PLUGIN_WEB = "dsh-web-search"
PLUGIN_CHAT_GUARD = "chat-mode-guard"

EMPTY_PARAMS: dict[str, Any] = {"type": "object", "properties": {}, "required": []}

_WORKSPACE_MAX_READ_BYTES = 1_000_000
_WORKSPACE_BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".gz", ".tar", ".7z", ".rar", ".exe", ".dll", ".so", ".bin",
}


def _params(
    properties: dict[str, Any] | None = None,
    required: list[str] | None = None,
) -> dict[str, Any]:
    """构造 OpenAI tools 参数 schema。"""
    return {
        "type": "object",
        "properties": properties or {},
        "required": required or [],
    }


def _limit(args: dict[str, Any], default: int = 10, maximum: int = 50) -> int:
    try:
        value = int(args.get("limit") or default)
    except (TypeError, ValueError):
        value = default
    return max(1, min(value, maximum))


def _set_int(args: dict[str, Any], key: str, default: int, low: int, high: int) -> int:
    try:
        value = int(args.get(key) if args.get(key) is not None else default)
    except (TypeError, ValueError):
        value = default
    return max(low, min(value, high))


def _iso(value: Any) -> str:
    return value.isoformat() if value else ""


def _requester(args: dict[str, Any]) -> str:
    """从执行参数中取调用者身份；缺失时拒绝访问用户私有数据。"""
    user_id = str(args.get("_user_id") or "").strip()
    if not user_id:
        raise ValueError("该工具需要登录用户身份，请通过平台对话或携带访问令牌的 MCP 调用")
    return user_id


def _is_admin(user_id: str) -> bool:
    """调用者是否超级管理员（管理员可跨用户查看，普通用户只能看自己）。"""
    if not user_id:
        return False
    from ...rbac import is_superuser, user_codes

    with SessionLocal() as db:
        return is_superuser(user_codes(db, user_id))


def _workspace_target(path: str):
    """把相对路径解析到平台工作区内，拒绝目录穿越。"""
    from ....config import settings

    root = settings.workspace.resolve()
    target = (root / (path or "")).resolve()
    if target != root and not target.is_relative_to(root):
        raise ValueError("路径必须位于平台工作区内")
    return root, target


def _blocks_text(blocks: Any) -> str:
    """从消息内容块里提取纯文本（忽略图片等非文本块）。"""
    parts: list[str] = []
    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        text = block.get("text") or block.get("content") or ""
        if text:
            parts.append(str(text))
    return "\n".join(parts)
