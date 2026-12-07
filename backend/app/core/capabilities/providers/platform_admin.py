"""平台管理类只读能力：MCP 服务器、插件、工作区文件、审计、账号与记忆。"""
from __future__ import annotations

from typing import Any

from ..registry import capability
from ._platform_shared import (
    _WORKSPACE_BINARY_SUFFIXES,
    _WORKSPACE_MAX_READ_BYTES,
    EMPTY_PARAMS,
    PLUGIN_CORE,
    SessionLocal,
    _is_admin,
    _iso,
    _limit,
    _params,
    _requester,
    _set_int,
    _workspace_target,
)


@capability(
    "list_mcp_servers",
    kind="platform",
    title="MCP 服务器列表",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "列出已配置的 MCP 客户端服务器（不返回 header 值）",
        "parameters": EMPTY_PARAMS,
    },
)
def list_mcp_servers(_args: dict[str, Any]) -> list[dict[str, Any]]:
    """已配置的 MCP 客户端服务器（不返回 header 值等敏感信息）。"""
    from ....models import McpServer

    with SessionLocal() as db:
        rows = db.query(McpServer).order_by(McpServer.created_at).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "transport": row.transport,
            "url": row.url or "",
            "command": row.command or "",
            "enabled": row.enabled,
            "tool_call_timeout_ms": row.tool_call_timeout_ms,
            "header_names": sorted((row.headers or {}).keys()),
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


@capability(
    "list_plugins",
    kind="platform",
    title="插件清单",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "列出插件清单：类型、来源、启用状态与工具数量",
        "parameters": _params(
            {"limit": {"type": "integer", "description": "返回条数，1-200，默认 50"}}
        ),
    },
)
def list_plugins(args: dict[str, Any]) -> list[dict[str, Any]]:
    """插件清单（名称、类型、来源、启用状态与工具数量）。"""
    from ....models import Plugin

    limit = _limit(args, 50, 200)
    with SessionLocal() as db:
        rows = db.query(Plugin).order_by(Plugin.installed_at).limit(limit).all()
    return [
        {
            "key": row.key,
            "name": row.name,
            "version": row.version,
            "kind": row.kind,
            "source": row.source,
            "origin": row.origin,
            "enabled": row.enabled,
            "tool_count": len(row.tools or []),
            "installed_at": _iso(row.installed_at),
        }
        for row in rows
    ]


@capability(
    "list_workspace_files",
    kind="platform",
    title="工作区目录",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "浏览平台工作区目录（相对路径，禁止越界）",
        "parameters": _params(
            {
                "path": {"type": "string", "description": "相对工作区的目录路径，空表示根目录"},
                "limit": {"type": "integer", "description": "返回条目数，1-500，默认 100"},
            }
        ),
    },
)
def list_workspace_files(args: dict[str, Any]) -> dict[str, Any]:
    """浏览平台工作区目录（相对路径，禁止越界）。"""
    path = str(args.get("path") or "").strip()
    limit = _limit(args, 100, 500)
    root, target = _workspace_target(path)
    if not target.exists():
        raise ValueError(f"路径不存在: {path or '/'}")
    if target.is_file():
        return {
            "path": target.relative_to(root).as_posix(),
            "type": "file",
            "size_bytes": target.stat().st_size,
            "entries": [],
        }
    entries = sorted(target.iterdir(), key=lambda item: (item.is_file(), item.name))
    return {
        "path": target.relative_to(root).as_posix() if target != root else "",
        "type": "dir",
        "entries": [
            {
                "name": item.name,
                "type": "dir" if item.is_dir() else "file",
                "size_bytes": 0 if item.is_dir() else item.stat().st_size,
            }
            for item in entries[:limit]
        ],
    }


@capability(
    "read_workspace_file",
    kind="platform",
    title="读取工作区文件",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "读取工作区内的文本文件内容（限制 1MB 与二进制扩展名）",
        "parameters": _params(
            {
                "path": {"type": "string", "description": "相对工作区的文件路径"},
                "max_chars": {
                    "type": "integer",
                    "description": "最多返回字符数，100-100000，默认 8000",
                },
            },
            ["path"],
        ),
    },
)
def read_workspace_file(args: dict[str, Any]) -> dict[str, Any]:
    """读取工作区内的文本文件（限制大小与扩展名）。"""
    path = str(args.get("path") or "").strip()
    if not path:
        raise ValueError("缺少参数 path")
    max_chars = _set_int(args, "max_chars", 8000, 100, 100000)
    root, target = _workspace_target(path)
    if not target.is_file():
        raise ValueError(f"文件不存在: {path}")
    if target.suffix.lower() in _WORKSPACE_BINARY_SUFFIXES:
        raise ValueError(f"二进制文件不支持读取: {target.suffix}")
    size = target.stat().st_size
    if size > _WORKSPACE_MAX_READ_BYTES:
        raise ValueError(f"文件过大（{size} 字节），上限 {_WORKSPACE_MAX_READ_BYTES} 字节")
    text = target.read_text(encoding="utf-8", errors="replace")
    return {
        "path": target.relative_to(root).as_posix(),
        "size_bytes": size,
        "truncated": len(text) > max_chars,
        "content": text[:max_chars],
    }


@capability(
    "list_audit_logs",
    kind="platform",
    title="审计日志",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "查询系统审计日志，可按用户名与模块过滤",
        "parameters": _params(
            {
                "username": {"type": "string", "description": "可选，按用户名过滤"},
                "module": {"type": "string", "description": "可选，按模块过滤"},
                "limit": {"type": "integer", "description": "返回条数，1-100，默认 20"},
            }
        ),
    },
)
def list_audit_logs(args: dict[str, Any]) -> list[dict[str, Any]]:
    """系统审计日志（可按用户名与模块过滤）。"""
    from ....models import AuditLog

    username = str(args.get("username") or "").strip()
    module = str(args.get("module") or "").strip()
    limit = _limit(args, 20, 100)
    with SessionLocal() as db:
        query = db.query(AuditLog)
        if username:
            query = query.filter(AuditLog.username == username)
        if module:
            query = query.filter(AuditLog.module == module)
        rows = query.order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [
        {
            "id": row.id,
            "username": row.username,
            "module": row.module,
            "action": row.action,
            "method": row.method,
            "path": row.path,
            "status_code": row.status_code,
            "duration_ms": row.duration_ms,
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


@capability(
    "list_users",
    kind="platform",
    title="用户列表",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "列出平台用户（不含口令哈希与手机号明文）",
        "parameters": _params(
            {"limit": {"type": "integer", "description": "返回条数，1-200，默认 50"}}
        ),
    },
)
def list_users(args: dict[str, Any]) -> list[dict[str, Any]]:
    """平台用户列表（不返回口令哈希、盐与手机号明文）。"""
    from ....models import User

    limit = _limit(args, 50, 200)
    with SessionLocal() as db:
        rows = db.query(User).order_by(User.created_at).limit(limit).all()
    return [
        {
            "username": row.username,
            "display_name": row.display_name,
            "department": row.department,
            "auth_source": row.auth_source,
            "phone_bound": bool(row.phone),
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


@capability(
    "list_roles",
    kind="platform",
    title="角色列表",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "列出 RBAC 角色、权限码与绑定用户数",
        "parameters": EMPTY_PARAMS,
    },
)
def list_roles(_args: dict[str, Any]) -> list[dict[str, Any]]:
    """RBAC 角色及其绑定用户数。"""
    from sqlalchemy import func

    from ....models import Role, UserRole

    with SessionLocal() as db:
        rows = db.query(Role).order_by(Role.created_at).all()
        counts = dict(
            db.query(UserRole.role_id, func.count(UserRole.user_id))
            .group_by(UserRole.role_id)
            .all()
        )
    return [
        {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "permissions": row.permissions,
            "is_builtin": row.is_builtin,
            "user_count": int(counts.get(row.id) or 0),
        }
        for row in rows
    ]


@capability(
    "list_memories",
    kind="platform",
    title="长期记忆",
    plugin_key=PLUGIN_CORE,
    metadata={
        "description": "列出长期记忆条目，可按用户过滤",
        "parameters": _params(
            {
                "user_id": {"type": "string", "description": "可选，按用户过滤"},
                "limit": {"type": "integer", "description": "返回条数，1-100，默认 20"},
            }
        ),
    },
)
def list_memories(args: dict[str, Any]) -> list[dict[str, Any]]:
    """长期记忆条目（可按用户过滤）。"""
    from ....models import MemoryItem

    requester = _requester(args)
    user_id = str(args.get("user_id") or "").strip()
    # 普通用户忽略 user_id 参数，强制只返回自己的记忆；管理员可跨用户查询
    if not _is_admin(requester):
        user_id = requester
    limit = _limit(args, 20, 100)
    with SessionLocal() as db:
        query = db.query(MemoryItem)
        if user_id:
            query = query.filter(MemoryItem.user_id == user_id)
        rows = query.order_by(MemoryItem.updated_at.desc()).limit(limit).all()
    return [
        {
            "id": row.id,
            "user_id": row.user_id,
            "category": row.category,
            "source": row.source,
            "content": row.content[:500],
            "hits": row.hits,
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]
