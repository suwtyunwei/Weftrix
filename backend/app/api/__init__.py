"""API 路由聚合。

除 /api/auth/login 与 /api/health 外全部要求认证令牌；
SSE 流端点通过 ?token= 查询参数认证（EventSource 无法携带请求头）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..core.security import require_auth
from . import (
    agent_teams,
    agents,
    audit,
    auth,
    chat,
    dsh_upgrade,
    dsh_web,
    kb,
    knowledge_base,
    ldap_settings,
    mcp_servers,
    memory,
    model_configs,
    oidc_auth,
    oidc_settings,
    openapi_catalog,
    plugins,
    presets,
    public_agent,
    rbac,
    runtime_settings,
    scheduled_tasks,
    sessions,
    skills,
    sms_settings,
    suggest,
    traces,
    usage,
    web_search,
    workspace,
)

api_router = APIRouter()
api_router.include_router(auth.router)  # 公开
api_router.include_router(oidc_auth.router)  # 公开：单点登录跳转与回调
# 公开：已发布智能体的外部调用（自带 Agent 级凭证校验 + 域名白名单）
api_router.include_router(public_agent.router)
# 公开但校验 Bridge-Token：MCP 桥接子进程回调（ask_user 等），无法携带用户登录态
api_router.include_router(chat.internal_router)

_protected = [
    sessions.router,
    chat.router,
    agents.router,
    agent_teams.router,
    mcp_servers.router,
    model_configs.router,
    plugins.router,
    presets.router,
    skills.router,
    traces.router,
    usage.router,
    workspace.router,
    scheduled_tasks.router,
    knowledge_base.router,
    kb.router,
    web_search.router,
    sms_settings.router,
    openapi_catalog.router,
    memory.router,
    suggest.router,
    ldap_settings.router,
    oidc_settings.router,
    rbac.router,
    dsh_web.router,
    dsh_upgrade.router,
    runtime_settings.router,
    audit.router,
]
for r in _protected:
    api_router.include_router(r, dependencies=[Depends(require_auth)])
