"""平台基础信息、健康检查与会话/轨迹查询能力。

能力 id 沿用裸名（``platform_info`` 等），与内置插件声明、MCP 工具名保持一致。
"""
from __future__ import annotations

import json
from typing import Any

from ..registry import capability
from ._platform_shared import (
    EMPTY_PARAMS,
    PLUGIN_CORE,
    SessionLocal,
    _blocks_text,
    _is_admin,
    _iso,
    _limit,
    _params,
    _requester,
)


@capability(
    "platform_info",
    kind="platform",
    title="平台信息",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "读取平台名称、版本、当前运行时模式与 SDK 可用性",
        "parameters": EMPTY_PARAMS,
    },
)
def platform_info(_args: dict[str, Any]) -> dict[str, Any]:
    """平台名称、版本与当前运行时模式。"""
    from ....config import settings
    from ...dsh_runtime import DshRuntime

    return {
        "name": "Weftrix",
        "version": "0.1.1",
        "tagline": "让智能，触手可及",
        "dsh_runtime_mode": settings.dsh_runtime_mode,
        "dsh_sdk_available": DshRuntime.sdk_available(),
    }


@capability(
    "platform_health",
    kind="platform",
    title="平台健康检查",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "平台健康检查：数据库连通、运行时模式、当前默认模型与各域资源数量",
        "parameters": EMPTY_PARAMS,
    },
)
def platform_health(_args: dict[str, Any]) -> dict[str, Any]:
    """平台健康度：数据库连通、运行时模式、当前默认模型与各域资源数量。"""
    from sqlalchemy import func, text

    from ....config import settings
    from ....models import (
        ChatSession,
        KnowledgeBase,
        McpServer,
        ModelConfig,
        Plugin,
        ThirdPartyKnowledgeBase,
    )
    from ...dsh_runtime import DshRuntime

    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
        active = db.query(ModelConfig).filter(ModelConfig.is_active.is_(True)).first()
        counts = {
            "sessions": db.query(func.count(ChatSession.id)).scalar() or 0,
            "knowledge_bases": db.query(func.count(KnowledgeBase.id)).scalar() or 0,
            "third_party_knowledge_bases": db.query(
                func.count(ThirdPartyKnowledgeBase.id)
            ).scalar()
            or 0,
            "mcp_servers": db.query(func.count(McpServer.id)).scalar() or 0,
            "plugins": db.query(func.count(Plugin.id)).scalar() or 0,
        }
    return {
        "status": "ok",
        "database": "ok",
        "dsh_runtime_mode": settings.dsh_runtime_mode,
        "dsh_sdk_available": DshRuntime.sdk_available(),
        "active_model": (
            {"name": active.name, "provider": active.provider, "model": active.model}
            if active is not None
            else None
        ),
        "counts": counts,
    }


@capability(
    "list_sessions",
    kind="platform",
    title="最近会话",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "列出最近的聊天会话（id、标题、创建时间）",
        "parameters": _params(
            {"limit": {"type": "integer", "description": "返回条数，1-50，默认 10"}}
        ),
    },
)
def list_sessions(args: dict[str, Any]) -> list[dict[str, Any]]:
    """最近会话列表（id、标题、创建时间）。"""
    from ....models import ChatSession

    requester = _requester(args)
    with SessionLocal() as db:
        query = db.query(ChatSession)
        if not _is_admin(requester):
            query = query.filter(ChatSession.user_id == requester)
        rows = query.order_by(ChatSession.created_at.desc()).limit(_limit(args)).all()
        return [
            {"id": s.id, "title": s.title, "created_at": _iso(s.created_at)} for s in rows
        ]


@capability(
    "search_messages",
    kind="platform",
    title="历史消息检索",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "按关键词检索平台历史消息文本，返回命中片段",
        "parameters": _params(
            {
                "query": {"type": "string", "description": "检索关键词"},
                "limit": {"type": "integer", "description": "返回条数，1-20，默认 5"},
            },
            ["query"],
        ),
    },
)
def search_messages(args: dict[str, Any]) -> list[dict[str, Any]]:
    """按关键词检索历史消息文本，返回命中片段。"""
    from ....models import ChatSession, Message

    query = str(args.get("query") or "").strip()
    if not query:
        raise ValueError("search_messages 需要 query 参数")
    requester = _requester(args)
    limit = _limit(args, default=5, maximum=20)
    with SessionLocal() as db:
        messages = db.query(Message)
        if not _is_admin(requester):
            messages = messages.filter(
                Message.session_id.in_(
                    db.query(ChatSession.id).filter(ChatSession.user_id == requester)
                )
            )
        rows = messages.order_by(Message.created_at.desc()).limit(200).all()
        hits: list[dict[str, Any]] = []
        for message in rows:
            text = " ".join(
                str(block.get("text") or "")
                for block in (message.content_blocks or [])
                if isinstance(block, dict) and block.get("type") == "text"
            )
            if query.lower() in text.lower():
                hits.append(
                    {
                        "session_id": message.session_id,
                        "role": message.role,
                        "snippet": text[:200],
                        "created_at": _iso(message.created_at),
                    }
                )
            if len(hits) >= limit:
                break
        return hits


@capability(
    "get_session_messages",
    kind="platform",
    title="会话消息",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "读取指定会话的最近消息（按时间正序）",
        "parameters": _params(
            {
                "session_id": {"type": "string", "description": "会话 id"},
                "role": {"type": "string", "description": "可选，按角色过滤：user | assistant"},
                "limit": {"type": "integer", "description": "返回条数，1-100，默认 20"},
            },
            ["session_id"],
        ),
    },
)
def get_session_messages(args: dict[str, Any]) -> dict[str, Any]:
    """读取指定会话的最近消息（按时间正序返回）。"""
    from ....models import ChatSession, Message

    session_id = str(args.get("session_id") or "").strip()
    if not session_id:
        raise ValueError("缺少参数 session_id")
    role = str(args.get("role") or "").strip()
    limit = _limit(args, 20, 100)
    requester = _requester(args)
    with SessionLocal() as db:
        session = db.get(ChatSession, session_id)
        if session is None:
            raise ValueError(f"会话不存在: {session_id}")
        if session.user_id != requester and not _is_admin(requester):
            raise ValueError("无权访问该会话")
        query = db.query(Message).filter(Message.session_id == session_id)
        if role:
            query = query.filter(Message.role == role)
        rows = list(reversed(query.order_by(Message.created_at.desc()).limit(limit).all()))
        return {
            "session": {
                "id": session.id,
                "title": session.title,
                "created_at": _iso(session.created_at),
            },
            "messages": [
                {
                    "id": row.id,
                    "role": row.role,
                    "text": _blocks_text(row.content_blocks)[:2000],
                    "total_tokens": row.total_tokens,
                    "created_at": _iso(row.created_at),
                }
                for row in rows
            ],
        }


@capability(
    "list_traces",
    kind="platform",
    title="运行轨迹",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "列出会话的运行轨迹事件，可按 event_type 过滤",
        "parameters": _params(
            {
                "session_id": {"type": "string", "description": "会话 id"},
                "event_type": {"type": "string", "description": "可选，如 tool/call、kb/search"},
                "limit": {"type": "integer", "description": "返回条数，1-200，默认 50"},
            },
            ["session_id"],
        ),
    },
)
def list_traces(args: dict[str, Any]) -> dict[str, Any]:
    """列出会话的运行轨迹事件（可按 event_type 过滤）。"""
    from ....models import ChatSession, TraceEvent

    session_id = str(args.get("session_id") or "").strip()
    if not session_id:
        raise ValueError("缺少参数 session_id")
    event_type = str(args.get("event_type") or "").strip()
    limit = _limit(args, 50, 200)
    requester = _requester(args)
    with SessionLocal() as db:
        session = db.get(ChatSession, session_id)
        if session is None:
            raise ValueError(f"会话不存在: {session_id}")
        if session.user_id != requester and not _is_admin(requester):
            raise ValueError("无权访问该会话轨迹")
        query = db.query(TraceEvent).filter(TraceEvent.session_id == session_id)
        if event_type:
            query = query.filter(TraceEvent.event_type == event_type)
        rows = query.order_by(TraceEvent.id.desc()).limit(limit).all()
    return {
        "session_id": session_id,
        "events": [
            {
                "id": row.id,
                "run_id": row.run_id,
                "seq": row.seq,
                "event_type": row.event_type,
                "payload": json.dumps(row.payload or {}, ensure_ascii=False)[:400],
                "created_at": _iso(row.created_at),
            }
            for row in reversed(rows)
        ],
    }
