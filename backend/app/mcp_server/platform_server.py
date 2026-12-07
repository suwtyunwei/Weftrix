"""平台 MCP Server。

把平台自身能力暴露为标准 MCP 工具（streamable-http），既可被外部 MCP
客户端接入，也会被注册回 dsh 的 MCP 客户端形成自闭环：
agent 可通过 mcp__platform__list_sessions 等工具感知平台状态。

实现约定：
- 所有工具复用 ``core.platform_capabilities`` 的同一批 handler，避免 MCP
  与内置插件各维护一套查询逻辑；
- 只暴露查询类能力，业务写入仍走页面与 RBAC，防止 MCP 客户端绕过权限模型；
- 涉及密钥、口令哈希、header 值的字段一律不返回。
"""
from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import parse_qs

from fastmcp import FastMCP
from fastmcp.exceptions import McpError
from fastmcp.server.dependencies import get_http_request
from fastmcp.server.middleware import Middleware

from ..core.platform_capabilities import CAPABILITIES

mcp = FastMCP(
    name="weftrix-platform",
    instructions=(
        "Weftrix 智能体平台内置 MCP Server，提供平台信息的只读查询能力："
        "会话与消息、运行轨迹、Agent 预设、模型配置、用量、知识库、"
        "MCP 客户端、插件、工作区文件、审计日志、用户与角色、长期记忆，"
        "以及知识库检索与联网搜索。"
        "写操作（增删改配置、删除会话等）不在 MCP 暴露，请通过平台页面完成。"
    ),
)


def _run(name: str, args: dict[str, Any]) -> Any:
    """复用平台进程内能力注册表；携带令牌时注入调用者身份用于数据隔离。"""
    payload = dict(args)
    identity = _request_identity()
    if identity:
        payload.setdefault("_user_id", identity[0])
    return CAPABILITIES[name]["handler"](payload)


# ---------------------------------------------------------------- 平台与健康
@mcp.tool()
def platform_info() -> dict:
    """返回平台基本信息（名称、版本、运行时模式）。"""
    return _run("platform_info", {})


@mcp.tool()
def platform_health() -> dict:
    """平台健康检查：数据库连通、运行时模式、当前默认模型与各域资源数量。"""
    return _run("platform_health", {})


# ---------------------------------------------------------------- 会话与轨迹
@mcp.tool()
def list_sessions(limit: int = 10) -> list[dict]:
    """列出最近的聊天会话（id、标题、创建时间）。"""
    return _run("list_sessions", {"limit": limit})


@mcp.tool()
def get_session_messages(session_id: str, role: str = "", limit: int = 20) -> dict:
    """读取指定会话的最近消息（按时间正序）。

    Args:
        session_id: 会话 id。
        role: 可选，按角色过滤：user / assistant。
        limit: 返回条数，1-100，默认 20。
    """
    return _run(
        "get_session_messages", {"session_id": session_id, "role": role, "limit": limit}
    )


@mcp.tool()
def search_messages(query: str, limit: int = 5) -> list[dict]:
    """按关键词检索历史消息文本内容。"""
    return _run("search_messages", {"query": query, "limit": limit})


@mcp.tool()
def list_traces(session_id: str, event_type: str = "", limit: int = 50) -> dict:
    """列出会话的运行轨迹事件，可按 event_type 过滤（如 tool/call、kb/search）。"""
    return _run(
        "list_traces",
        {"session_id": session_id, "event_type": event_type, "limit": limit},
    )


# ---------------------------------------------------------------- 预设与模型
@mcp.tool()
def list_presets() -> list[dict]:
    """列出全部 Preset（名称、模式、描述、是否启用）。"""
    return _run("list_presets", {})


@mcp.tool()
def list_model_configs() -> list[dict]:
    """列出全部模型配置（不含 api_key 等敏感字段）。"""
    return _run("list_model_configs", {})


# ---------------------------------------------------------------- 用量
@mcp.tool()
def usage_summary(days: int = 14, tz_offset: int = 0) -> dict:
    """汇总 Token 用量：今日、区间总量、每日趋势、模型分布。

    Args:
        days: 统计天数，1-90，默认 14。
        tz_offset: 时区偏移（分钟），取前端 getTimezoneOffset()，UTC+8 为 -480。
    """
    return _run("usage_summary", {"days": days, "tz_offset": tz_offset})


# ---------------------------------------------------------------- 多 Agent 协作
@mcp.tool()
def agent_teams_status() -> dict:
    """读取多 Agent 协作开关、团队运行统计与最近团队。"""
    return _run("agent_teams_status", {})


@mcp.tool()
def agent_teams_list_teams(limit: int = 10) -> list[dict]:
    """列出最近的团队运行（团队名、目标、状态、任务完成/失败统计）。"""
    return _run("agent_teams_list_teams", {"limit": limit})


@mcp.tool()
def agent_teams_team_detail(team_id: str) -> dict:
    """查看单个团队的成员名册、任务图、依赖与产出。"""
    return _run("agent_teams_team_detail", {"team_id": team_id})


@mcp.tool()
def agent_teams_plan(goal: str) -> dict:
    """按模板预览目标的任务拆解、负责人与依赖关系（不执行）。"""
    return _run("agent_teams_plan", {"goal": goal})


# ---------------------------------------------------------------- 知识库
@mcp.tool()
def kb_status() -> dict:
    """读取知识库对接状态：是否启用、类型、知识库名称与检索参数（脱敏）。"""
    return _run("kb_status", {})


@mcp.tool()
def kb_search(question: str, top_k: int = 5) -> list[dict]:
    """在预设绑定的知识库中检索，返回片段、相似度与来源。

    每个片段带 citation「知识库：X｜文档：Y」，回答时应原样标注来源。
    """
    return _run("kb_search", {"question": question, "top_k": top_k})


@mcp.tool()
def kb_list_datasets() -> list[dict]:
    """列出自有知识库、已保存的第三方连接与其可见数据集。"""
    return _run("kb_list_datasets", {})


@mcp.tool()
def list_own_knowledge_bases() -> list[dict]:
    """列出平台自有知识库及其文档数、切片数与启用状态。"""
    return _run("list_own_knowledge_bases", {})


@mcp.tool()
def list_kb_documents(kb_id: str = "", kb_name: str = "", limit: int = 50) -> dict:
    """列出某个自有知识库下的文档（按 kb_id 或 kb_name 定位）。"""
    return _run(
        "list_kb_documents",
        {"kb_id": kb_id, "kb_name": kb_name, "limit": limit},
    )


# ---------------------------------------------------------------- MCP 客户端
@mcp.tool()
def list_mcp_servers() -> list[dict]:
    """列出已配置的 MCP 客户端服务器（不返回 header 值等敏感信息）。"""
    return _run("list_mcp_servers", {})


@mcp.tool()
async def list_mcp_tools(server: str = "", limit: int = 50) -> dict:
    """实时连接 MCP 客户端服务器并汇总其工具清单。

    Args:
        server: 可选，MCP 服务器名；省略时聚合全部已启用服务器。
        limit: 返回条数，1-200，默认 50。
    """
    from ..core.mcp_registry import list_all_tools, list_server_tools
    from ..database import SessionLocal
    from ..models import McpServer

    with SessionLocal() as db:
        if server:
            row = db.query(McpServer).filter(McpServer.name == server).first()
            if row is None:
                raise ValueError(f"MCP 服务器不存在: {server}")
            if not row.enabled:
                raise ValueError(f"MCP 服务器未启用: {server}")
            tools = await list_server_tools(row)
            errors: dict[str, str] = {}
        else:
            tools, errors = await list_all_tools(db)
    size = max(1, min(int(limit), 200))
    return {"total": len(tools), "tools": tools[:size], "errors": errors}


# ---------------------------------------------------------------- 插件与工作区
@mcp.tool()
def list_plugins(limit: int = 50) -> list[dict]:
    """列出插件清单：类型、来源、启用状态与工具数量。"""
    return _run("list_plugins", {"limit": limit})


@mcp.tool()
def list_workspace_files(path: str = "", limit: int = 100) -> dict:
    """浏览平台工作区目录（相对路径，禁止越界）。"""
    return _run("list_workspace_files", {"path": path, "limit": limit})


@mcp.tool()
def read_workspace_file(path: str, max_chars: int = 8000) -> dict:
    """读取工作区内的文本文件内容（限制 1MB 与二进制扩展名）。"""
    return _run("read_workspace_file", {"path": path, "max_chars": max_chars})


# ---------------------------------------------------------------- 审计与账号
@mcp.tool()
def list_audit_logs(username: str = "", module: str = "", limit: int = 20) -> list[dict]:
    """查询系统审计日志，可按用户名与模块过滤。"""
    return _run(
        "list_audit_logs",
        {"username": username, "module": module, "limit": limit},
    )


@mcp.tool()
def list_users(limit: int = 50) -> list[dict]:
    """列出平台用户（不含口令哈希与手机号明文）。"""
    return _run("list_users", {"limit": limit})


@mcp.tool()
def list_roles() -> list[dict]:
    """列出 RBAC 角色、权限码与绑定用户数。"""
    return _run("list_roles", {})


@mcp.tool()
def list_memories(user_id: str = "", limit: int = 20) -> list[dict]:
    """列出长期记忆条目，可按用户过滤。"""
    return _run("list_memories", {"user_id": user_id, "limit": limit})


# ---------------------------------------------------------------- 联网与模式识别
@mcp.tool()
def web_search(query: str, max_results: int = 5) -> dict:
    """使用设置中配置的搜索引擎执行联网检索（返回标题、URL、摘要）。"""
    return _run("web_search", {"query": query, "max_results": max_results})


@mcp.tool()
def web_search_status() -> dict:
    """查看联网搜索是否开启、当前搜索引擎与最大结果数（不含密钥）。"""
    return _run("web_search_status", {})


@mcp.tool()
def chat_mode_guard(text: str) -> dict:
    """判断提问是否需要写入/执行类 Agent 能力（使用当前默认模型，失败时按纯对话处理）。"""
    from ..database import SessionLocal
    from ..models import ModelConfig

    with SessionLocal() as db:
        cfg = db.query(ModelConfig).filter(ModelConfig.is_active.is_(True)).first()
        args: dict[str, Any] = {"text": text}
        if cfg is not None:
            args.update(
                {
                    "base_url": cfg.base_url or "",
                    "api_key": cfg.api_key or "",
                    "model": cfg.model or "",
                }
            )
    return _run("chat_mode_guard", args)


# ---------------------------------------------------------------- 令牌访问控制
# 每个 MCP 工具对应的权限码；值为空表示登录即可调用（平台基础信息）。
# 未登记的工具在携带令牌访问时一律拒绝，避免新增工具漏配导致越权。
TOOL_PERMISSIONS: dict[str, str] = {
    "platform_info": "",
    "platform_health": "",
    "web_search_status": "",
    "chat_mode_guard": "",
    "list_sessions": "sessions.read",
    "get_session_messages": "sessions.read",
    "search_messages": "sessions.read",
    "list_traces": "traces.read",
    "list_presets": "presets.read",
    "list_model_configs": "models.read",
    "usage_summary": "usage.read",
    "agent_teams_status": "agent_teams.read",
    "agent_teams_list_teams": "agent_teams.read",
    "agent_teams_team_detail": "agent_teams.read",
    "agent_teams_plan": "agent_teams.read",
    "kb_status": "knowledge_base.read",
    "kb_search": "knowledge_base.read",
    "kb_list_datasets": "knowledge_base.read",
    "list_own_knowledge_bases": "knowledge_base.read",
    "list_kb_documents": "knowledge_base.read",
    "list_mcp_servers": "mcp.read",
    "list_mcp_tools": "mcp.read",
    "list_plugins": "plugins.read",
    "list_workspace_files": "workspace.read",
    "read_workspace_file": "workspace.read",
    "list_audit_logs": "audit.read",
    "list_users": "rbac.manage",
    "list_roles": "rbac.manage",
    "list_memories": "memory.read",
    "web_search": "knowledge_base.read",
}

_IDENTITY_KEY = "aiops_mcp_identity"


def _extract_mcp_token(scope: dict) -> str:
    """从请求头 / 查询参数中取令牌：Bearer、X-MCP-Token 或 ?token=。"""
    headers: dict[str, str] = {}
    for raw_key, raw_value in scope.get("headers", []):
        headers[raw_key.decode("latin-1").lower()] = raw_value.decode("latin-1")
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    token = headers.get("x-mcp-token", "").strip()
    if token:
        return token
    query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
    return (query.get("token") or [""])[0].strip()


async def _send_json(send: Any, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}, ensure_ascii=False).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("latin-1")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def _request_identity() -> tuple[str, set[str] | None] | None:
    """读取当前 HTTP 请求已解析的令牌身份；非 HTTP（进程内调用）返回 None。"""
    try:
        request = get_http_request()
    except RuntimeError:
        return None
    return request.scope.get("state", {}).get(_IDENTITY_KEY)


def _allowed_by_token(username: str, scopes: set[str] | None, code: str) -> bool:
    """判断令牌在该用户名下是否拥有指定权限码（用户权限 ∩ 令牌范围）。

    scopes 为 None 表示令牌跟随账号权限（个人中心默认行为）。
    """
    from ..core.rbac import effective_codes, is_superuser, user_codes
    from ..database import SessionLocal

    with SessionLocal() as db:
        codes = effective_codes(user_codes(db, username), scopes)
    return is_superuser(codes) or code in codes


_AUTH_CACHE: dict[str, Any] = {"at": 0.0, "enabled": False}
_AUTH_TTL = 3.0
_AUTH_ENABLED_DETAIL = (
    "平台 MCP 已开启鉴权：请在「个人中心 - 访问令牌」创建令牌，"
    "并通过 Authorization: Bearer <令牌> / X-MCP-Token / ?token= 访问"
)


def auth_required() -> bool:
    """平台 MCP 是否开启鉴权（数据库单例配置，短缓存避免每请求查库）。"""
    now = time.time()
    if now - float(_AUTH_CACHE["at"]) < _AUTH_TTL:
        return bool(_AUTH_CACHE["enabled"])
    from ..database import SessionLocal
    from ..models import PlatformMcpAuth

    try:
        with SessionLocal() as db:
            row = db.get(PlatformMcpAuth, "default")
            enabled = bool(row.token_enabled) if row is not None else False
    except Exception:  # noqa: BLE001 - 数据库暂不可用时沿用上次结果，避免意外放行
        return bool(_AUTH_CACHE["enabled"])
    _AUTH_CACHE.update({"at": now, "enabled": enabled})
    return enabled


def clear_auth_cache() -> None:
    """鉴权开关变更后立即失效缓存，下一次请求重新读库。"""
    _AUTH_CACHE["at"] = 0.0


class McpTokenAuthMiddleware:
    """ASGI 包装：按平台配置决定是否强制鉴权，并校验令牌身份。

    - 未开启鉴权：不携带令牌时保持原有匿名可用行为（内网自闭环场景）；
    - 已开启鉴权：必须携带令牌，缺失直接返回 401，提示使用个人中心访问令牌；
    - 携带无效 / 过期 / 已撤销令牌时始终返回 401，避免客户端拿到含糊的协议层错误。
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    @property
    def lifespan(self) -> Any:
        return self.app.lifespan

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        token = _extract_mcp_token(scope)
        if token:
            from ..core.security import resolve_identity

            try:
                username, scopes = resolve_identity(token)
            except Exception as exc:  # noqa: BLE001 - 认证失败统一按 401 返回
                detail = getattr(exc, "detail", "") or "访问令牌无效、已过期或已撤销"
                await _send_json(send, 401, str(detail))
                return
            scope.setdefault("state", {})[_IDENTITY_KEY] = (username, scopes)
        elif auth_required():
            await _send_json(send, 401, _AUTH_ENABLED_DETAIL)
            return
        await self.app(scope, receive, send)


class TokenScopeMiddleware(Middleware):
    """工具级权限控制：令牌只能调用其权限范围内的 MCP 工具。"""

    async def on_call_tool(self, context: Any, call_next: Any) -> Any:
        identity = _request_identity()
        if identity is None:
            return await call_next(context)
        username, scopes = identity
        name = context.message.name
        if name not in TOOL_PERMISSIONS:
            raise McpError(403, f"当前令牌无权调用工具：{name}")
        code = TOOL_PERMISSIONS[name]
        if code and not _allowed_by_token(username, scopes, code):
            raise McpError(403, f"当前令牌缺少 {code} 权限，无法调用工具 {name}")
        return await call_next(context)

    async def on_list_tools(self, context: Any, call_next: Any) -> Any:
        result = await call_next(context)
        identity = _request_identity()
        if identity is None:
            return result
        username, scopes = identity

        def _keep(tool: Any) -> bool:
            code = TOOL_PERMISSIONS.get(tool.name)
            if code is None:
                return False
            return not code or _allowed_by_token(username, scopes, code)

        # 不同 fastmcp 版本分别返回 ListToolsResult 或工具列表
        if hasattr(result, "tools"):
            result.tools = [tool for tool in result.tools if _keep(tool)]
            return result
        return [tool for tool in result if _keep(tool)]


mcp.add_middleware(TokenScopeMiddleware())


def create_mcp_app(path: str = "/mcp"):
    """创建可挂载到 FastAPI 的 streamable-http ASGI 应用（带令牌鉴权）。"""
    return McpTokenAuthMiddleware(mcp.http_app(path=path))
