"""RBAC 权限目录、角色解析与 HTTP 权限中间件。

权限码约定：
- 模块级：<模块>.<动作>，如 models.read / models.manage；
- 资源级：<模块>.<动作>:<资源 id>，如 presets.read:<preset_id>、
  knowledge_base.manage:<kb_id>，用于把授权精确到某个 Agent 预设 / 知识库；
- 超级管理员角色持有通配权限 "*"，拥有全部权限。

中间件对 /api 下所有业务接口强制校验权限码，只有登录、健康检查、文档
与内部桥接接口属于公开端点；未登记权限策略的接口一律拒绝（不默认放行）。
"""
from __future__ import annotations

from contextvars import ContextVar

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import Role, User, UserRole
from .security import resolve_identity

SUPERUSER_PERMISSION = "*"

# 当前请求若使用个人访问令牌，这里保存其权限范围（None 表示登录会话令牌）。
# require_auth 在每个请求上下文写入，has_permission 读取后与用户角色权限取交集。
_ACTIVE_TOKEN_SCOPES: ContextVar[frozenset[str] | None] = ContextVar(
    "active_token_scopes", default=None
)


def set_active_token_scopes(scopes: set[str] | None) -> None:
    """记录当前请求令牌的权限范围（登录会话令牌传 None）。"""
    _ACTIVE_TOKEN_SCOPES.set(frozenset(scopes) if scopes is not None else None)


def current_token_scopes() -> set[str] | None:
    """当前请求令牌的权限范围；None 表示登录会话令牌（不限制）。"""
    scopes = _ACTIVE_TOKEN_SCOPES.get()
    return set(scopes) if scopes is not None else None


def effective_codes(user_permissions: set[str], scopes: set[str] | frozenset[str] | None) -> set[str]:
    """计算令牌实际生效的权限码：用户权限 ∩ 令牌范围。

    scopes 为 None 时表示登录会话，直接返回用户权限；用户是超级管理员（*）
    时以令牌范围为准，令牌声明 * 时以用户权限为准。
    """
    if scopes is None:
        return set(user_permissions)
    scope_set = set(scopes)
    if SUPERUSER_PERMISSION in user_permissions:
        return scope_set
    if SUPERUSER_PERMISSION in scope_set:
        return set(user_permissions)
    return set(user_permissions) & scope_set


PERMISSION_CATALOG: list[dict] = [
    {
        "module": "会话与对话",
        "items": [
            {"code": "sessions.read", "label": "会话查看", "description": "查看会话列表、历史消息与归档预览"},
            {"code": "sessions.manage", "label": "会话管理", "description": "重命名、归档、删除会话，维护自动归档配置"},
            {"code": "chat.run", "label": "对话运行", "description": "创建会话、发送消息、执行工具与查看运行流"},
            {"code": "chat.agent", "label": "Agent 模式", "description": "使用 Agent 智能体模式，规划并调用工具执行写文件、命令等任务"},
            {"code": "files.read", "label": "附件访问", "description": "访问会话上传的图片、PDF 等附件静态资源"},
        ],
    },
    {
        "module": "运行与用量",
        "items": [
            {"code": "traces.read", "label": "轨迹查看", "description": "查看 Agent 运行轨迹、事件流与调用链"},
            {"code": "usage.read", "label": "用量查看", "description": "查看 token 用量与成本统计"},
            {"code": "workspace.read", "label": "工作区查看", "description": "查看会话工作区目录、文件与预览"},
            {"code": "workspace.manage", "label": "工作区管理", "description": "切换工作区、上传与删除工作区文件"},
        ],
    },
    {
        "module": "定时任务",
        "items": [
            {"code": "schedules.read", "label": "定时任务查看", "description": "查看定时任务、执行状态与结果"},
            {"code": "schedules.manage", "label": "定时任务管理", "description": "创建、编辑、暂停、运行与删除定时任务"},
        ],
    },
    {
        "module": "模型与预设",
        "items": [
            {"code": "models.read", "label": "模型查看", "description": "查看模型配置与厂商目录"},
            {"code": "models.manage", "label": "模型管理", "description": "新增、修改、删除与激活模型配置"},
            {"code": "presets.read", "label": "预设查看", "description": "查看 Agent 预设；可细化到指定预设"},
            {"code": "presets.manage", "label": "预设管理", "description": "新增、修改、删除 Agent 预设；可细化到指定预设"},
            {"code": "skills.read", "label": "技能查看", "description": "查看技能列表与技能指令内容"},
            {"code": "skills.manage", "label": "技能管理", "description": "新增、修改、启停与删除技能，并在 Agent 预设中绑定"},
        ],
    },
    {
        "module": "记忆",
        "items": [
            {"code": "memory.read", "label": "记忆查看", "description": "查看个人长期记忆条目与记忆配置"},
            {"code": "memory.manage", "label": "记忆管理", "description": "新增、删除记忆条目与修改个人记忆配置"},
            {"code": "memory.admin", "label": "记忆平台策略", "description": "修改平台级记忆运行策略、审核与归档其他用户记忆"},
            {"code": "memory.team", "label": "团队共享记忆", "description": "读写团队共享记忆（后端按团队上下文隔离）"},
        ],
    },
    {
        "module": "能力集成",
        "items": [
            {"code": "mcp.read", "label": "MCP 查看", "description": "查看 MCP 客户端与服务端配置"},
            {"code": "mcp.manage", "label": "MCP 管理", "description": "新增、修改、删除 MCP 配置"},
            {"code": "plugins.read", "label": "插件查看", "description": "查看已安装插件与插件市场"},
            {"code": "plugins.manage", "label": "插件管理", "description": "安装、启停、测试与删除插件"},
            {"code": "agent_teams.read", "label": "多 Agent 查看", "description": "查看多 Agent 协作配置与团队状态"},
            {"code": "agent_teams.manage", "label": "多 Agent 配置", "description": "开启多 Agent 协作并配置团队角色与编排参数"},
            {"code": "knowledge_base.read", "label": "知识库查看", "description": "查看第三方知识库配置与自有知识库；可细化到指定知识库"},
            {"code": "knowledge_base.manage", "label": "知识库管理", "description": "管理知识库文档、问答对与外部接入；可细化到指定知识库"},
        ],
    },
    {
        "module": "安全与权限",
        "items": [
            {"code": "ldap.manage", "label": "LDAP 接入", "description": "配置 LDAP 目录、测试连接与同步用户"},
            {"code": "oidc.manage", "label": "OIDC", "description": "配置 OIDC Provider 接入参数与端点"},
            {"code": "rbac.manage", "label": "权限管控", "description": "管理角色、用户授权与权限清单"},
            {"code": "sms.manage", "label": "短信平台", "description": "配置阿里云 / 华为云短信通道与手机验证码登录"},
            {"code": "audit.read", "label": "系统审计", "description": "查看全平台所有用户的功能使用与访问审计记录"},
        ],
    },
    {
        "module": "平台能力",
        "items": [
            {"code": "openapi.read", "label": "接口目录", "description": "查看平台 OpenAPI 能力目录，用于外部系统集成"},
        ],
    },
]

ALL_PERMISSION_CODES: set[str] = {
    item["code"] for group in PERMISSION_CATALOG for item in group["items"]
}

# 可细化到具体资源实例的权限码：权限码 -> 资源类型
RESOURCE_SCOPES: dict[str, str] = {
    "presets.read": "preset",
    "presets.manage": "preset",
    "knowledge_base.read": "kb",
    "knowledge_base.manage": "kb",
}


def parse_permission(code: str) -> tuple[str, str]:
    """拆分权限码：presets.read:abc -> ("presets.read", "abc")。"""
    base, sep, resource_id = (code or "").partition(":")
    return base, (resource_id if sep else "")


def roles_of(db: Session, user: User) -> list[Role]:
    """查询用户拥有的角色。"""
    return (
        db.query(Role)
        .join(UserRole, UserRole.role_id == Role.id)
        .filter(UserRole.user_id == user.id)
        .order_by(Role.created_at)
        .all()
    )


def permissions_of(db: Session, user: User) -> set[str]:
    """汇总用户所有角色的权限码。"""
    codes: set[str] = set()
    for role in roles_of(db, user):
        for code in role.permissions or []:
            if isinstance(code, str):
                codes.add(code)
    return codes


def user_codes(db: Session, username: str) -> set[str]:
    """按用户名汇总权限码（用户不存在返回空集合）。"""
    user = db.query(User).filter(User.username == username).first()
    return permissions_of(db, user) if user is not None else set()


def is_superuser(codes: set[str]) -> bool:
    return SUPERUSER_PERMISSION in codes


def permission_scope(codes: set[str], base_code: str) -> tuple[bool, set[str]]:
    """解析某权限的授权范围：返回 (是否全部授权, 被单独授权的资源 id 集合)。"""
    if SUPERUSER_PERMISSION in codes or base_code in codes:
        return True, set()
    prefix = f"{base_code}:"
    ids = {code[len(prefix):] for code in codes if code.startswith(prefix)}
    ids.discard("")
    return False, ids


def scope_union(codes: set[str], *base_codes: str) -> tuple[bool, set[str]]:
    """合并多个权限码的授权范围（如 read + manage）。"""
    all_granted = False
    ids: set[str] = set()
    for base in base_codes:
        granted, scoped = permission_scope(codes, base)
        all_granted = all_granted or granted
        ids |= scoped
    return all_granted, ids


def has_permission(db: Session, username: str, code: str) -> bool:
    """按用户名判断模块级权限（超级管理员直接放行）。

    若当前请求使用个人访问令牌，则只在令牌声明的权限范围内判断，
    防止「拥有该权限的账号用窄权限令牌」绕过令牌范围。
    """
    codes = effective_codes(user_codes(db, username), _ACTIVE_TOKEN_SCOPES.get())
    return is_superuser(codes) or code in codes


def has_scoped_permission(codes: set[str], base_code: str, resource_id: str | None) -> bool:
    """判断是否拥有某权限：资源 id 为空时要求模块级授权。"""
    if SUPERUSER_PERMISSION in codes or base_code in codes:
        return True
    if not resource_id:
        return False
    return f"{base_code}:{resource_id}" in codes


def has_any_scope(codes: set[str], base_code: str) -> bool:
    """是否拥有该权限的任意范围（模块级或任一资源级）。"""
    granted, ids = permission_scope(codes, base_code)
    return granted or bool(ids)


# 管理权限隐含查看能力（资源级授权同样生效）
_IMPLIED_BY: dict[str, str] = {
    "presets.read": "presets.manage",
    "skills.read": "skills.manage",
    "knowledge_base.read": "knowledge_base.manage",
}

# ---------------------------------------------------------------- 中间件
# 前缀 -> (只读权限, 写入权限, 资源类型, 恒按只读处理的路径前缀)；按 "/" 边界匹配
_PATH_RULES: list[tuple[str, str, str, str | None, tuple[str, ...]]] = [
    ("/api/sessions", "sessions.read", "sessions.manage", None, ()),
    # 智能体生成与发布：复用 Agent 预设的读写权限
    ("/api/agents", "presets.read", "presets.manage", None, ()),
    # 对话开关 → 联网搜索插件启停属于插件管理动作
    ("/api/chat/web-search/state", "chat.run", "plugins.manage", None, ()),
    ("/api/chat", "chat.run", "chat.run", None, ()),
    ("/api/traces", "traces.read", "traces.read", None, ()),
    ("/api/usage", "usage.read", "usage.read", None, ()),
    ("/api/workspace", "workspace.read", "workspace.manage", None, ()),
    ("/api/scheduled-tasks", "schedules.read", "schedules.manage", None, ()),
    # 平台记忆策略：查看沿用 memory.read，写操作仅 memory.admin（超管 * 放行）
    ("/api/memory/policy", "memory.read", "memory.admin", None, ()),
    ("/api/memory", "memory.read", "memory.manage", None, ()),
    # 问题推荐：普通会话用户可读配置与推荐问题；改配置需要知识库管理权限
    ("/api/suggest", "sessions.read", "knowledge_base.manage", None, ()),
    ("/api/openapi", "openapi.read", "openapi.read", None, ()),
    ("/api/audit", "audit.read", "audit.read", None, ()),
    ("/api/dsh-web", "plugins.read", "plugins.manage", None, ()),
    ("/api/dsh-upgrade", "plugins.read", "plugins.manage", None, ()),
    ("/api/runtime", "plugins.read", "plugins.manage", None, ()),
    ("/api/agent-teams", "agent_teams.read", "agent_teams.manage", None, ()),
    ("/api/knowledge-base", "knowledge_base.read", "knowledge_base.manage", None, ()),
    ("/api/web-search", "knowledge_base.read", "knowledge_base.manage", None, ()),
    (
        "/api/kb",
        "knowledge_base.read",
        "knowledge_base.manage",
        "kb",
        ("/api/kb/search",),
    ),
    (
        "/api/presets",
        "presets.read",
        "presets.manage",
        "preset",
        (),
    ),
    ("/api/skills", "skills.read", "skills.manage", None, ()),
    ("/api/models", "models.read", "models.manage", None, ()),
    ("/api/mcp", "mcp.read", "mcp.manage", None, ()),
    ("/api/plugins", "plugins.read", "plugins.manage", None, ()),
    ("/api/ldap", "ldap.manage", "ldap.manage", None, ()),
    ("/api/oidc", "oidc.manage", "oidc.manage", None, ()),
    ("/api/rbac", "rbac.manage", "rbac.manage", None, ()),
    ("/api/sms", "sms.manage", "sms.manage", None, ()),
    ("/api/files", "files.read", "files.read", None, ()),
]
_READ_METHODS = {"GET", "HEAD", "OPTIONS"}
# 公开端点：登录认证、健康检查、API 文档、内部桥接（自带 Bridge-Token 校验）
_PUBLIC_PREFIXES = (
    "/api/auth",
    "/api/health",
    "/api/docs",
    "/api/redoc",
    "/api/chat/internal",
    # 已发布智能体的外部调用：凭证按 Agent 校验，不走平台登录态
    "/api/public",
)
_PUBLIC_EXACT = ("/api/openapi.json",)
# /api/kb 下非资源 id 的保留段
_KB_RESERVED_SEGMENTS = {"meta", "embedding-models", "documents", "qa-pairs", "search"}


def _is_public(path: str) -> bool:
    if path in _PUBLIC_EXACT:
        return True
    return any(path == prefix or path.startswith(f"{prefix}/") for prefix in _PUBLIC_PREFIXES)


def _match_rule(
    path: str,
) -> tuple[str, str, str, str | None, tuple[str, ...]] | None:
    for prefix, read_code, write_code, resource, always_read in _PATH_RULES:
        if path == prefix or path.startswith(f"{prefix}/"):
            return prefix, read_code, write_code, resource, always_read
    return None


def _resource_id(path: str, prefix: str, resource: str | None) -> str | None:
    """从路径中解析资源 id；返回 None 表示集合/未知资源。"""
    if not resource:
        return None
    rest = path[len(prefix):].strip("/")
    if not rest:
        return None
    first = rest.split("/", 1)[0]
    if resource == "kb" and first in _KB_RESERVED_SEGMENTS:
        return None
    return first


def _extract_token(request: Request) -> str:
    auth = request.headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.query_params.get("token") or ""


async def rbac_middleware(request: Request, call_next):
    """对 /api 下所有业务接口强制校验权限码，未通过返回 401/403 JSON。"""
    path = request.url.path
    if not path.startswith("/api/") or _is_public(path):
        return await call_next(request)

    rule = _match_rule(path)
    if rule is None:
        # 未登记权限策略的接口默认拒绝，避免新增接口漏配导致越权
        return JSONResponse(
            status_code=403,
            content={"detail": "该接口未配置权限策略，已按最小权限原则拒绝访问"},
        )

    prefix, read_code, write_code, resource, always_read = rule
    method = request.method.upper()
    read_only = method in _READ_METHODS or any(
        path == item or path.startswith(f"{item}/") for item in always_read
    )
    required = read_code if read_only else write_code
    resource_id = _resource_id(path, prefix, resource)

    token = _extract_token(request)
    if not token:
        return JSONResponse(status_code=401, content={"detail": "未登录"})
    try:
        username, scopes = resolve_identity(token)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    # 个人访问令牌按声明的权限范围收敛，避免令牌越权
    set_active_token_scopes(scopes)
    with SessionLocal() as db:
        codes = effective_codes(user_codes(db, username), scopes)
    implied = _IMPLIED_BY.get(required)
    if is_superuser(codes) or required in codes:
        allowed = True
    elif resource and resource_id:
        # 单资源接口：必须精确匹配 presets.read:<id> / knowledge_base.manage:<id>
        allowed = f"{required}:{resource_id}" in codes or (
            implied is not None and f"{implied}:{resource_id}" in codes
        )
    elif resource and (read_only or _is_unresolved_subresource(path, prefix, resource)):
        # 资源列表与按子资源 id 操作的接口：允许资源级授权用户访问，
        # 具体归属校验由接口内部按资源范围完成
        allowed = has_any_scope(codes, required) or (
            implied is not None and has_any_scope(codes, implied)
        )
    else:
        # 集合写入（新建资源）与普通模块：必须拥有模块级权限
        allowed = False

    if not allowed:
        return JSONResponse(
            status_code=403,
            content={"detail": f"权限不足：需要 {required} 权限，请联系管理员分配角色"},
        )
    return await call_next(request)


def _is_unresolved_subresource(path: str, prefix: str, resource: str | None) -> bool:
    """路径指向子资源 id（如 /api/kb/documents/<doc_id>），无法直接解析所属知识库。"""
    if resource != "kb":
        return False
    rest = path[len(prefix):].strip("/")
    first = rest.split("/", 1)[0]
    return first in {"documents", "qa-pairs"}
