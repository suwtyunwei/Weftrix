"""开放平台 API 目录：从应用 OpenAPI 规范汇总全部接口，供设置面板展示。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/openapi", tags=["openapi"])

# 按路径第二段归类；顺序即前端展示顺序
_GROUPS: list[tuple[str, str]] = [
    ("auth", "认证授权"),
    ("health", "平台状态"),
    ("sessions", "会话管理"),
    ("chat", "对话运行"),
    ("models", "模型配置"),
    ("presets", "Agent 预设"),
    ("agents", "智能体工坊"),
    ("agent-teams", "多 Agent 协作"),
    ("public", "对外智能体"),
    ("mcp", "MCP 客户端"),
    ("plugins", "插件市场"),
    ("skills", "技能管理"),
    ("knowledge-base", "自有知识库"),
    ("kb", "知识库连接"),
    ("memory", "长期记忆"),
    ("scheduled-tasks", "定时任务"),
    ("workspace", "工作区"),
    ("traces", "运行轨迹"),
    ("audit", "审计日志"),
    ("usage", "用量统计"),
    ("web-search", "联网搜索"),
    ("sms", "短信通道"),
    ("suggest", "智能建议"),
    ("runtime", "运行时设置"),
    ("dsh-upgrade", "运行时升级"),
    ("dsh-web", "运行时 Web"),
    ("ldap", "LDAP 接入"),
    ("oidc", "OIDC 登录"),
    ("rbac", "权限管控"),
    ("files", "附件服务"),
    ("openapi", "开放平台"),
]
_GROUP_LABELS = dict(_GROUPS)
_METHOD_ORDER = {"get": 0, "post": 1, "put": 2, "patch": 3, "delete": 4}
_PUBLIC_PATHS = {"/api/auth/login", "/api/health"}


def _group_key(path: str) -> str:
    parts = [p for p in path.split("/") if p]
    return parts[1] if len(parts) > 1 else "misc"


@router.get("/catalog")
def get_catalog(request: Request) -> dict[str, Any]:
    """汇总平台全部 API：分组、方法、路径、说明、是否需要令牌与文档锚点。"""
    schema = request.app.openapi()
    buckets: dict[str, list[dict[str, Any]]] = {}
    for path, operations in (schema.get("paths") or {}).items():
        if not path.startswith("/api/"):
            continue
        for method, op in operations.items():
            if method not in _METHOD_ORDER:
                continue
            key = _group_key(path)
            tags = op.get("tags") or []
            tag = tags[0] if tags else key
            operation_id = op.get("operationId") or ""
            buckets.setdefault(key, []).append(
                {
                    "method": method.upper(),
                    "path": path,
                    "summary": op.get("summary") or "",
                    "description": op.get("description") or "",
                    "auth": path not in _PUBLIC_PATHS,
                    "has_body": bool(op.get("requestBody")),
                    "tags": tags,
                    "docs_url": f"/docs#/{tag}/{operation_id}" if operation_id else "/docs",
                }
            )

    groups: list[dict[str, Any]] = []
    for key, label in _GROUPS:
        items = buckets.get(key)
        if not items:
            continue
        items.sort(key=lambda i: (i["path"], _METHOD_ORDER[i["method"].lower()]))
        groups.append({"key": key, "label": label, "count": len(items), "endpoints": items})
    # 未归类路径兜底，避免新增模块被遗漏
    for key, items in buckets.items():
        if key in _GROUP_LABELS:
            continue
        items.sort(key=lambda i: (i["path"], _METHOD_ORDER[i["method"].lower()]))
        groups.append({"key": key, "label": key, "count": len(items), "endpoints": items})

    total = sum(group["count"] for group in groups)
    return {
        "title": schema.get("info", {}).get("title", "Weftrix"),
        "version": schema.get("info", {}).get("version", ""),
        "base_path": "/api",
        "docs_url": request.app.docs_url or "/docs",
        "openapi_url": request.app.openapi_url or "/openapi.json",
        "total": total,
        "groups": groups,
    }
