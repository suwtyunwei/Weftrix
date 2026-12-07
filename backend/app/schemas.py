"""Pydantic 请求/响应模型（API 层契约）。"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, PlainSerializer, ValidationInfo, field_validator

# SQLite 不保存时区，读出来是 naive datetime（实际存的是 UTC）。
# 响应序列化时统一补上 UTC 偏移，前端 new Date() 才能正确换算成本地时间。
UtcDatetime = Annotated[
    datetime,
    PlainSerializer(
        lambda v: (
            v.replace(tzinfo=UTC) if v.tzinfo is None else v.astimezone(UTC)
        ).isoformat(),
        return_type=str,
    ),
]


# ---------- 通用 ----------
class ORMModel(BaseModel):
    model_config = {"from_attributes": True}


# ---------- 模型配置 ----------
class ModelConfigIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    provider: str = "deepseek-official"
    model: str = "deepseek-v4-flash"
    base_url: str | None = None
    api_key: str | None = None
    reasoning_effort: Literal["low", "medium", "high", "max"] | None = None
    max_tokens: int | None = Field(default=None, gt=0)


class ModelConfigOut(ModelConfigIn, ORMModel):
    id: str
    is_active: bool
    created_at: UtcDatetime


# ---------- 第三方厂商接入 ----------
class ProviderOptionOut(BaseModel):
    """下拉可选的厂商，附带该厂商常用模型。"""

    provider: str
    label: str
    base_url: str
    models: list[str] = Field(default_factory=list)


class ProviderConnectIn(BaseModel):
    """一键接入：识别后的厂商 + 选定模型，落库为模型配置。"""

    api_key: str = Field(min_length=8, max_length=4096)
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=200)
    name: str | None = Field(default=None, max_length=64)


# ---------- Preset ----------
class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""
    system_prompt: str = ""
    mode: Literal["standard", "aiops", "creator", "plugin", "coding"] = "standard"
    # 启用的 MCP 服务器 id；None=不限制（继承全部已启用），[]=明确不启用
    mcp_server_ids: list[str] | None = None
    # 启用的插件 id；None=不限制（继承全部已启用），[]=明确不启用
    plugin_ids: list[str] | None = None
    # 绑定的技能 id；None / [] 表示不绑定（未绑定预设不受技能影响）
    skill_ids: list[str] | None = None
    # 绑定的知识库（数据集）：仅绑定后该 Preset 的 kb_search 才能检索
    kb_dataset_id: str | None = None
    kb_dataset_name: str | None = None
    # 输出来源引用：开启时回答要求标注知识库来源（关闭则不注入标注要求、不落库来源）
    citation_enabled: bool = True
    # 是否为该预设启用「对话问题推荐」（平台开关也需同时开启才生效）
    suggest_enabled: bool = False
    # 绑定的运行模型；None 表示跟随会话选择 / 平台默认模型
    model_config_id: str | None = None

    @field_validator("skill_ids")
    @classmethod
    def _dedupe_skill_ids(cls, value: list[str] | None) -> list[str] | None:
        """技能绑定按顺序去重，避免同一技能重复注入。"""
        if value is None:
            return None
        return list(dict.fromkeys(value))


class PresetOut(PresetIn, ORMModel):
    id: str
    # default=平台/手动创建，studio=智能体工坊自动生成
    origin: str = "default"
    is_active: bool
    created_at: UtcDatetime


# ---------- 技能 ----------
class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""
    # 技能指令正文：绑定预设后注入系统提示词
    instruction: str = ""
    enabled: bool = True


class SkillOut(SkillIn, ORMModel):
    id: str
    # manual=手工创建，zip=上传技能包
    source: str = "manual"
    package_name: str | None = None
    files: list[str] | None = None
    # 开发者：创建 / 上传技能的用户名；历史数据为空
    author: str = ""
    # 绑定的 Agent（预设）数量
    bound_agent_count: int = 0
    created_at: UtcDatetime
    updated_at: UtcDatetime


# ---------- MCP 服务器 ----------
class McpServerIn(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    transport: Literal["stdio", "streamable-http"]
    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    cwd: str | None = None
    url: str | None = None
    headers: dict[str, str] | None = None
    tool_call_timeout_ms: int = 60000
    fail_on_startup_error: bool = False
    enabled: bool = True


class McpServerOut(McpServerIn, ORMModel):
    id: str
    created_at: UtcDatetime


class McpToolOut(BaseModel):
    server: str
    name: str
    full_name: str  # mcp__<serverName>__<tool>
    description: str = ""


class PlatformMcpAuthIn(BaseModel):
    """平台 MCP Server 鉴权开关：开启后必须携带个人中心创建的访问令牌。"""

    token_enabled: bool


# ---------- 插件 ----------
class PluginToolIn(BaseModel):
    """插件声明的工具：参数 schema + HTTP 请求模板（字符串中的 {arg} 由调用参数填充）。

    ``capability`` 仅供平台内置插件使用，指向进程内能力实现，优先于 request。
    """

    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    request: dict[str, Any] = Field(default_factory=dict)  # method/url/headers/params/body/timeout
    capability: str = ""  # 平台内置能力标识（仅 source=builtin 可用）


class PluginIn(BaseModel):
    key: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    name: str = Field(min_length=1, max_length=64)
    version: str = "1.0.0"
    author: str = ""
    description: str = ""
    kind: Literal["prompt", "tool"] = "prompt"
    system_prompt: str = ""
    tools: list[PluginToolIn] | None = None
    # 插件贡献的前端 UI 声明：routes / settingsTabs（component 仅允许本地白名单 key）
    ui: dict[str, Any] = Field(default_factory=dict)
    source: Literal["local", "upload", "cordis-market", "builtin"] = "local"
    enabled: bool = True


class PluginOut(PluginIn, ORMModel):
    id: str
    installed_at: UtcDatetime
    # 来源分类：builtin(平台内置) / market(插件市场) / local(自研或第三方)
    origin: str = "local"

    @field_validator("tools", mode="before")
    @classmethod
    def _tools_default(cls, v: Any) -> Any:
        """ORM 里 tools 可能为 None，API 层统一返回空列表。"""
        return v if v is not None else []

    @field_validator("ui", mode="before")
    @classmethod
    def _ui_default(cls, v: Any) -> Any:
        """ORM 里 ui 可能为 None（旧数据），API 层统一返回空对象。"""
        return v if v is not None else {}


class PluginTestIn(BaseModel):
    """插件自测：不填 tool 时仅返回注入内容预览。"""

    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)


class PluginTestOut(BaseModel):
    ok: bool
    kind: str
    prompt_preview: str = ""
    tool_names: list[str] = Field(default_factory=list)
    result: str = ""
    latency_ms: int = 0
    error: str | None = None


class MarketInstallIn(BaseModel):
    """市场插件安装：npm 包名，支持 @scope/name 形式。"""

    name: str = Field(pattern=r"^[@A-Za-z0-9._/-]{1,120}$")
    # 兼容模式：允许平台自动授予 dsh 版本豁免（--accept-risk）后重试安装
    allow_incompatible: bool = False


class DshWebGuiStartIn(BaseModel):
    """启动官方 DSH Web GUI：端口缺省时使用配置值，占用则自动顺延。"""

    port: int | None = Field(default=None, ge=1, le=65535)
    restart: bool = False


class DshUpgradeIn(BaseModel):
    """一键升级 / 回滚：缺省处理全部组件；force 表示忽略插件兼容性风险。"""

    components: list[Literal["cli", "sdk"]] | None = None
    force: bool = False


# ---------- 会话 / 消息 ----------
class SessionIn(BaseModel):
    title: str = "新会话"
    model_config_id: str | None = None
    preset_id: str | None = None
    workspace_dir: str | None = None
    pinned: bool = False


class SessionPatch(BaseModel):
    title: str | None = None
    model_config_id: str | None = None
    preset_id: str | None = None
    workspace_dir: str | None = None
    pinned: bool | None = None
    archived: bool | None = None


class SessionOut(SessionIn, ORMModel):
    id: str
    user_id: str | None = None
    archived: bool = False
    archived_at: UtcDatetime | None = None
    created_at: UtcDatetime


class MessageOut(ORMModel):
    id: str
    session_id: str
    role: str
    content_blocks: list[dict[str, Any]]
    created_at: UtcDatetime
    # 助手回复耗时（毫秒），用户消息为空
    duration_ms: int | None = None
    # 本轮累计 token 用量，用户消息为空
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


# ---------- 聊天 ----------
class RunOut(BaseModel):
    run_id: str
    session_id: str


class RunCodeIn(BaseModel):
    """运行聊天消息里的代码块：语言取代码块标记，代码为原文。"""

    language: str = ""
    code: str = ""
    timeout: int | None = None


class AskAnswerIn(BaseModel):
    """回答 agent 的提问；answer 为空字符串表示跳过。"""

    answer: str = ""


class AskCreateIn(BaseModel):
    """MCP 桥接子进程发起提问：把卡片推送到会话当前运行的前端并等待回答。"""

    session_id: str
    question: str
    title: str = ""
    placeholder: str = ""
    suggestions: list[str] = []


class TraceEventOut(ORMModel):
    id: int
    session_id: str
    run_id: str
    seq: int
    event_type: str
    payload: dict[str, Any]
    created_at: UtcDatetime


# ---------- 定时任务 ----------
class ScheduledTaskIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1)
    model_config_id: str | None = None
    preset_id: str | None = None
    skill_ids: list[str] = Field(default_factory=list)
    schedule_type: Literal["daily", "interval", "once"] = "daily"
    daily_time: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")
    interval_minutes: int = Field(default=60, ge=1, le=10080)
    run_at: UtcDatetime | None = None
    valid_until: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    enabled: bool = True


class ScheduledTaskOut(ScheduledTaskIn, ORMModel):
    id: str
    next_run_at: UtcDatetime | None = None
    last_run_at: UtcDatetime | None = None
    last_status: str = ""
    last_result: str = ""
    last_session_id: str | None = None
    created_by: str | None = None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ScheduledTaskRunOut(BaseModel):
    task_id: str
    session_id: str
    status: str
    result: str = ""


# ---------- 记忆 ----------
MemoryType = Literal["user", "episodic", "semantic", "procedural"]
MemoryStatus = Literal["pending", "active", "archived", "rejected"]
MemoryScope = Literal["user", "agent", "team"]


class MemoryConfigOut(BaseModel):
    """记忆功能配置（全局单例，默认关闭）。"""

    enabled: bool = False
    auto_capture: bool = True
    inject_limit: int = 12
    updated_at: UtcDatetime | None = None


class MemoryConfigIn(BaseModel):
    enabled: bool | None = None
    auto_capture: bool | None = None
    inject_limit: int | None = Field(default=None, ge=1, le=50)


class MemoryItemIn(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    category: Literal["preference", "fact", "instruction"] = "fact"
    memory_type: MemoryType | None = None
    scope: MemoryScope = "user"
    agent_id: str | None = Field(default=None, max_length=32)
    team_id: str | None = Field(default=None, max_length=32)
    importance: float = Field(default=0.7, ge=0, le=1)
    confidence: float = Field(default=0.9, ge=0, le=1)
    explicit: bool = True


class MemoryItemOut(ORMModel):
    id: str
    content: str
    category: str
    source: str
    session_id: str | None = None
    hits: int = 0
    created_at: UtcDatetime
    # Memory Center 扩展字段（旧前端可忽略）
    memory_type: str = "semantic"
    status: str = "active"
    scope: str = "user"
    agent_id: str | None = None
    team_id: str | None = None
    importance: float = 0.5
    confidence: float = 0.8
    explicit: bool = True
    conflict_with: str | None = None
    merged_into: str | None = None
    review_note: str = ""
    valid_until: UtcDatetime | None = None
    last_used_at: UtcDatetime | None = None
    updated_at: UtcDatetime | None = None


# ---------- Memory Center ----------
class MemoryPolicyOut(BaseModel):
    """平台级记忆运行策略（仅管理员可写）。"""

    enabled: bool = False
    auto_capture: bool = True
    inject_limit: int = 12
    auto_extract_mode: str = "hybrid"
    auto_organize: bool = True
    review_policy: str = "low_confidence"
    review_threshold: float = 0.6
    retrieval_mode: str = "hybrid"
    token_budget: int = 800
    max_recall: int = 12
    score_threshold: float = 0.15
    permission_scope: str = "private"
    lifecycle_days: int = 180
    extraction_model_id: str = ""
    embedding_model_id: str = ""
    updated_at: UtcDatetime | None = None


class MemoryPolicyIn(BaseModel):
    enabled: bool | None = None
    auto_capture: bool | None = None
    inject_limit: int | None = Field(default=None, ge=1, le=50)
    auto_extract_mode: Literal["rules", "hybrid"] | None = None
    auto_organize: bool | None = None
    review_policy: Literal["never", "low_confidence", "all"] | None = None
    review_threshold: float | None = Field(default=None, ge=0, le=1)
    retrieval_mode: Literal["keyword", "embedding", "hybrid"] | None = None
    token_budget: int | None = Field(default=None, ge=100, le=8000)
    max_recall: int | None = Field(default=None, ge=1, le=50)
    score_threshold: float | None = Field(default=None, ge=0, le=1)
    # user 为当前规范值；private 仅为兼容旧前端/旧配置保留，服务端会归一为 user
    permission_scope: Literal["private", "user", "agent", "team"] | None = None
    lifecycle_days: int | None = Field(default=None, ge=0, le=3650)
    extraction_model_id: str | None = None
    embedding_model_id: str | None = None


class MemoryPreferenceOut(BaseModel):
    """用户个人记忆偏好。"""

    enabled: bool = True
    auto_capture: bool = True
    token_budget: int = 0
    max_recall: int = 0
    updated_at: UtcDatetime | None = None


class MemoryPreferenceIn(BaseModel):
    enabled: bool | None = None
    auto_capture: bool | None = None
    token_budget: int | None = Field(default=None, ge=0, le=8000)
    max_recall: int | None = Field(default=None, ge=0, le=50)


class MemoryCenterItemOut(ORMModel):
    id: str
    user_id: str
    content: str
    category: str
    memory_type: str
    source: str
    status: str
    scope: str
    session_id: str | None = None
    agent_id: str | None = None
    team_id: str | None = None
    importance: float = 0.5
    confidence: float = 0.8
    explicit: bool = True
    hits: int = 0
    conflict_with: str | None = None
    merged_into: str | None = None
    review_note: str = ""
    source_ref: str = ""
    embedding_model: str = ""
    created_at: UtcDatetime
    updated_at: UtcDatetime | None = None
    valid_until: UtcDatetime | None = None
    last_used_at: UtcDatetime | None = None
    archived_at: UtcDatetime | None = None


class MemoryCenterItemUpdate(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=500)
    category: Literal["preference", "fact", "instruction"] | None = None
    memory_type: MemoryType | None = None
    status: MemoryStatus | None = None
    scope: MemoryScope | None = None
    agent_id: str | None = Field(default=None, max_length=32)
    team_id: str | None = Field(default=None, max_length=32)
    importance: float | None = Field(default=None, ge=0, le=1)
    confidence: float | None = Field(default=None, ge=0, le=1)
    explicit: bool | None = None
    valid_until: datetime | None = None
    review_note: str | None = Field(default=None, max_length=500)


class MemoryReviewIn(BaseModel):
    action: Literal["approve", "reject", "archive", "restore"]
    note: str = Field(default="", max_length=500)


class MemoryMergeIn(BaseModel):
    source_ids: list[str] = Field(min_length=1, max_length=20)
    content: str | None = Field(default=None, max_length=500)
    category: Literal["preference", "fact", "instruction"] | None = None
    memory_type: MemoryType | None = None


class MemoryVersionOut(ORMModel):
    id: str
    item_id: str
    version: int
    change_type: str
    changed_by: str
    created_at: UtcDatetime
    snapshot: dict[str, Any] = Field(default_factory=dict)


class MemoryOverviewOut(BaseModel):
    total: int = 0
    by_type: dict[str, int] = Field(default_factory=dict)
    by_status: dict[str, int] = Field(default_factory=dict)
    pending: int = 0
    conflicts: int = 0
    recent_7d: int = 0
    hits_total: int = 0
    injected_7d: int = 0
    tokens_7d: int = 0
    latest: list[MemoryCenterItemOut] = Field(default_factory=list)


class MemoryCenterListOut(BaseModel):
    items: list[MemoryCenterItemOut] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 20


class MemoryRetrievalItemOut(BaseModel):
    id: str
    content: str
    memory_type: str
    category: str
    score: float
    relevance: float
    importance: float
    confidence: float
    recency: float
    usage: float
    tokens: int
    injected: bool = True
    skip_reason: str = ""


class MemoryRetrievalSkippedOut(BaseModel):
    id: str
    content: str
    score: float
    reason: str


class MemoryRetrievalDebugOut(BaseModel):
    query: str
    mode: str
    embedding_used: bool = False
    embedding_error: str = ""
    latency_ms: int = 0
    token_budget: int = 0
    token_used: int = 0
    max_recall: int = 0
    threshold: float = 0
    items: list[MemoryRetrievalItemOut] = Field(default_factory=list)
    skipped: list[MemoryRetrievalSkippedOut] = Field(default_factory=list)
    log_id: str | None = None


class MemoryRetrievalLogOut(ORMModel):
    id: str
    user_id: str
    session_id: str | None = None
    run_id: str | None = None
    query: str
    latency_ms: int
    token_used: int
    injected_count: int
    recall: list[dict[str, Any]] = Field(default_factory=list)
    skipped: list[dict[str, Any]] = Field(default_factory=list)
    created_at: UtcDatetime


# ---------- 对话问题推荐 ----------
class SuggestConfigOut(BaseModel):
    """对话问题推荐配置（全局单例，默认关闭）。"""

    enabled: bool = False
    source: str = "kb"
    batch_size: int = 5
    updated_at: UtcDatetime | None = None


class SuggestConfigIn(BaseModel):
    enabled: bool | None = None
    source: Literal["kb", "model"] | None = None
    batch_size: int | None = Field(default=None, ge=3, le=8)


class SuggestQuestionOut(BaseModel):
    """一条推荐问题：source 标记生成来源（qa 问答对 / doc 文档 / keyword 关键词）。"""

    question: str
    source: str = "doc"


class SuggestQuestionsOut(BaseModel):
    enabled: bool = False
    kb_name: str | None = None
    items: list[SuggestQuestionOut] = []


# ---------- LDAP 接入 ----------
class LdapConfigIn(BaseModel):
    enabled: bool = True
    server_url: str = Field(min_length=1, max_length=256)
    bind_dn: str = ""
    # 留空表示提交时沿用数据库中的密码
    bind_password: str = ""
    base_dn: str = ""
    user_search_base: str = ""
    user_filter: str = "(cn={username})"
    user_dn_template: str = ""
    use_starttls: bool = False
    connect_timeout: int = Field(default=5, ge=1, le=30)
    default_role_id: str | None = None
    auto_create_user: bool = True


class LdapConfigOut(BaseModel):
    enabled: bool
    server_url: str
    bind_dn: str
    bind_password: str = ""
    bind_password_set: bool = False
    base_dn: str
    user_search_base: str
    user_filter: str
    user_dn_template: str
    use_starttls: bool
    connect_timeout: int
    default_role_id: str | None = None
    auto_create_user: bool
    updated_at: UtcDatetime | None = None


class LdapTestIn(LdapConfigIn):
    """测试连接：可选用 test_username / test_password 验证真实用户登录。"""

    test_username: str = ""
    test_password: str = ""


class LdapTestOut(BaseModel):
    ok: bool
    server_ok: bool = False
    user_ok: bool | None = None
    message: str = ""
    user_dn: str = ""
    display_name: str = ""
    mail: str = ""


class OidcConfigIn(BaseModel):
    enabled: bool = False
    issuer_url: str = ""
    logout_url: str = ""
    client_id: str = ""
    # 留空表示提交时沿用数据库中的 secret
    client_secret: str = ""
    redirect_uri: str = ""
    scope: str = "openid profile email"
    username_claim: str = "preferred_username"
    display_name_claim: str = "name"
    login_button_text: str = "一键单点登录"


class OidcConfigOut(BaseModel):
    enabled: bool
    issuer_url: str
    logout_url: str
    client_id: str
    client_secret: str = ""
    client_secret_set: bool = False
    redirect_uri: str
    scope: str
    username_claim: str
    display_name_claim: str
    login_button_text: str
    updated_at: UtcDatetime | None = None


# ---------- RBAC ----------
class RoleBrief(BaseModel):
    id: str
    name: str


class RoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""
    permissions: list[str] = Field(default_factory=list)


class RoleOut(RoleIn, ORMModel):
    id: str
    is_builtin: bool
    created_at: UtcDatetime


class RbacUserIn(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    password: str = Field(min_length=1, max_length=128)
    display_name: str = Field(default="", max_length=128)
    phone: str = Field(default="", max_length=32)
    role_ids: list[str] = Field(default_factory=list)


class UserPhoneIn(BaseModel):
    """绑定 / 解绑手机号（空字符串表示解绑）。"""

    phone: str = Field(default="", max_length=32)


class UserPasswordIn(BaseModel):
    """管理员重置本地用户登录密码。"""

    password: str = Field(min_length=1, max_length=128)


class UserRolesIn(BaseModel):
    role_ids: list[str] = Field(default_factory=list)


class RbacUserOut(BaseModel):
    id: str
    username: str
    display_name: str = ""
    auth_source: str = "local"
    phone: str = ""
    roles: list[RoleBrief] = Field(default_factory=list)
    created_at: UtcDatetime


class PermissionItemOut(BaseModel):
    code: str
    label: str
    description: str = ""


# ---------- 会话归档自动维护 ----------
class ArchiveConfigIn(BaseModel):
    """归档自动维护配置（开关 + 阈值）。"""

    enabled: bool = False
    # 未活跃天数阈值：最后一条消息距今 ≥ N 天则归档；N >= 1
    inactive_days_threshold: int = Field(default=7, ge=1, le=3650)


class ArchiveConfigOut(ArchiveConfigIn, ORMModel):
    updated_at: UtcDatetime | None = None


class ArchivePreviewItem(BaseModel):
    """预览里单个会话的活跃信息。"""

    id: str
    title: str
    user_id: str | None = None
    archived: bool
    created_at: UtcDatetime
    archived_at: UtcDatetime | None = None
    last_message_at: UtcDatetime | None = None
    inactive_days: int  # 距今未活跃天数（向下取整）
    will_archive: bool  # 按当前阈值是否会被自动归档


class ArchiveRunOut(BaseModel):
    """立即执行一次自动归档的结果。"""

    checked: int  # 未归档会话总数
    archived_count: int  # 本次新归档数量
    threshold_days: int
    archived_ids: list[str] = Field(default_factory=list)


class PermissionGroupOut(BaseModel):
    module: str
    items: list[PermissionItemOut]


# ---------- 多 Agent 协作 ----------
class AgentTeamRoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    role: str = Field(default="", max_length=64)
    description: str = Field(default="", max_length=256)
    # 成员模型模式：inherit（继承团队模型，0.1.0 默认）/ explicit（独立指定）/ route（智能路由）
    model_mode: Literal["inherit", "explicit", "route"] = "inherit"
    # explicit 模式下从模型管理列表中选择的模型配置 id
    model_config_id: str | None = Field(default=None, max_length=32)
    # 复用已有 Agent Preset：成员执行时应用该预设的系统提示词 / 技能 / MCP / 插件
    preset_id: str | None = Field(default=None, max_length=32)


class AgentTeamRoleOut(AgentTeamRoleIn):
    pass


class AgentTeamConfigIn(BaseModel):
    enabled: bool = False
    trigger: Literal["command", "always"] = "command"
    max_members: int = Field(default=4, ge=2, le=8)
    max_parallel: int = Field(default=2, ge=1, le=8)
    max_tasks: int = Field(default=8, ge=1, le=20)
    planning_mode: Literal["auto", "model", "template", "fast"] = "auto"
    task_timeout_s: int = Field(default=300, ge=30, le=1800)
    # 质量门禁：验证/审查阶段失败时团队门禁结论为 fail
    quality_gate: bool = True
    member_model_config_id: str | None = None
    # 任务级智能路由策略：quality / speed / cost
    routing_strategy: Literal["quality", "speed", "cost"] = "quality"
    # 模型故障切换：开启后按顺序切换备用模型
    failover_enabled: bool = False
    failover_model_ids: list[str] = Field(default_factory=list)
    # 同一模型的可重试次数（仅限可恢复错误）
    failover_retries: int = Field(default=1, ge=0, le=5)
    # 单次调用额外超时（秒），0=沿用任务超时
    failover_timeout_s: int = Field(default=0, ge=0, le=1800)
    roles: list[AgentTeamRoleIn] = Field(default_factory=list)


class AgentTeamConfigOut(AgentTeamConfigIn):
    updated_at: UtcDatetime | None = None
    # 内置插件 dsh-agent-teams 的启用状态：未启用时设置页只读
    plugin_enabled: bool = True


class AgentTeamPlanPreviewIn(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)
    use_model: bool = True


class AgentTeamPlanOut(BaseModel):
    team_name: str
    members: list[dict[str, Any]] = Field(default_factory=list)
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    source: str = "template"
    warning: str = ""


class AgentTeamLatestOut(BaseModel):
    team: dict[str, Any] | None = None


class AgentTeamSummaryOut(BaseModel):
    """团队看板列表项：只带统计与元信息，明细走详情接口。"""

    team_id: str
    session_id: str
    run_id: str
    session_title: str = ""
    team_name: str = "协作团队"
    goal: str = ""
    status: str = "running"
    phase: str = ""
    plan_source: str = ""
    member_count: int = 0
    task_total: int = 0
    task_completed: int = 0
    task_failed: int = 0
    task_active: int = 0
    started_at: int = 0
    ended_at: int | None = None
    duration_ms: int | None = None
    updated_at: UtcDatetime | None = None
    # 0.1.1：任务级路由策略、模型故障切换与队长模型
    captain_model: str = ""
    routing_strategy: str = ""
    failover_enabled: bool = False
    failover_count: int = 0


class AgentTeamListOut(BaseModel):
    teams: list[AgentTeamSummaryOut] = Field(default_factory=list)
    total: int = 0


class AgentTeamMemberTranscriptItemOut(BaseModel):
    """成员会话回放条目：一段推理/正文、一次工具调用或一条错误。"""

    kind: str = "content"  # content | reasoning | tool | error
    text: str = ""
    tool: str = ""
    phase: str = ""
    content: str = ""
    is_error: bool = False


class AgentTeamMemberTranscriptOut(BaseModel):
    """单个成员在一次团队运行中的完整会话回放。"""

    team_id: str
    team_name: str = "协作团队"
    goal: str = ""
    member: str
    role: str = ""
    status: str = ""
    model: str = ""
    task_id: str | None = None
    task_subject: str = ""
    prompt: str = ""
    output: str = ""
    items: list[AgentTeamMemberTranscriptItemOut] = Field(default_factory=list)
    truncated: bool = False
    started_at: int | None = None


# ---------- 知识库对接 ----------
class KnowledgeBaseConfigIn(BaseModel):
    enabled: bool = False
    provider: str = "auto"
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=512)
    dataset_id: str = Field(default="", max_length=128)
    dataset_name: str = Field(default="", max_length=256)
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    timeout_s: int = Field(default=20, ge=5, le=120)

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, value: str) -> str:
        value = (value or "auto").strip().lower()
        if value not in ("auto", "ragflow", "dify", "weknora"):
            raise ValueError("provider 仅支持 auto / ragflow / dify / weknora")
        return value


class KnowledgeBaseConfigOut(KnowledgeBaseConfigIn):
    """api_key 统一返回掩码；has_api_key 表示是否已保存密钥。"""

    api_key: str = ""
    has_api_key: bool = False
    updated_at: UtcDatetime | None = None


class ThirdPartyKbIn(BaseModel):
    """新增/编辑一条第三方知识库连接。"""

    name: str = Field(default="", max_length=128)
    enabled: bool = True
    provider: str = "auto"
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=512)
    dataset_id: str = Field(default="", max_length=128)
    dataset_name: str = Field(default="", max_length=256)
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    timeout_s: int = Field(default=20, ge=5, le=120)

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, value: str) -> str:
        value = (value or "auto").strip().lower()
        if value not in ("auto", "ragflow", "dify", "weknora"):
            raise ValueError("provider 仅支持 auto / ragflow / dify / weknora")
        return value


class ThirdPartyKbOut(ThirdPartyKbIn):
    """第三方知识库连接（api_key 返回掩码）。"""

    id: str
    provider_label: str = ""
    api_key: str = ""
    has_api_key: bool = False
    created_at: UtcDatetime | None = None
    updated_at: UtcDatetime | None = None


class KnowledgeBaseConnectionIn(BaseModel):
    """未保存配置时的临时连接参数（拉取知识库 / 测试连接）。

    provider 为 auto 时由服务端依次探测 RAGFlow / Dify / WeKnora，
    因此第三方只需填写服务地址与 API Key 即可拉取知识库。
    """

    provider: str = "auto"
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=512)
    timeout_s: int = Field(default=20, ge=5, le=120)

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, value: str) -> str:
        value = (value or "auto").strip().lower()
        if value not in ("auto", "ragflow", "dify", "weknora"):
            raise ValueError("provider 仅支持 auto / ragflow / dify / weknora")
        return value


class KnowledgeBaseTestIn(KnowledgeBaseConnectionIn):
    dataset_id: str = Field(default="", max_length=128)
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    question: str = Field(default="", max_length=500)


class KnowledgeBaseDatasetOut(BaseModel):
    id: str
    name: str
    document_count: int = 0
    chunk_count: int = 0
    description: str = ""


class KnowledgeBaseDatasetListOut(BaseModel):
    datasets: list[KnowledgeBaseDatasetOut] = Field(default_factory=list)
    total: int = 0
    # provider=auto 时返回实际识别到的服务商，便于前端回填保存
    provider: str = ""
    provider_label: str = ""


class KnowledgeBaseHitOut(BaseModel):
    content: str
    score: float | None = None
    source: str = ""
    dataset: str = ""


class KnowledgeBaseTestOut(BaseModel):
    ok: bool = True
    provider: str = "ragflow"
    provider_label: str = ""
    latency_ms: int = 0
    datasets: list[KnowledgeBaseDatasetOut] = Field(default_factory=list)
    dataset_count: int = 0
    dataset_id: str = ""
    dataset_name: str = ""
    sample_question: str = ""
    hits: list[KnowledgeBaseHitOut] = Field(default_factory=list)
    warning: str = ""


class KnowledgeBaseProviderOut(BaseModel):
    provider: str
    label: str
    description: str
    base_url_hint: str
    api_key_hint: str
    dataset_label: str


# ---------- 平台自有知识库 ----------
class OwnKnowledgeParserRule(BaseModel):
    """按文件类型配置的解析引擎路由规则。"""

    file_types: list[str] = Field(default_factory=list)
    engine: Literal["builtin", "deep"] = "builtin"


class OwnKnowledgeBaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=512)
    enabled: bool = True
    # document(文档类型) | qa(问答类型)
    kb_type: Literal["document", "qa"] = "document"
    # 向量化使用的嵌入模型；留空表示不启用向量检索（仅关键词）
    embedding_model_id: str = Field(default="", max_length=32)
    # 分块设置与解析引擎（知识库默认值，上传时可覆盖）
    chunk_size: int = Field(default=600, ge=100, le=4000)
    chunk_overlap: int = Field(default=80, ge=0, le=1000)
    chunk_strategy: Literal["auto", "fixed"] = "auto"
    separators: list[str] = Field(default_factory=list)
    parser_engine: Literal["auto", "builtin", "deep"] = "auto"
    # 按文件类型的解析引擎规则；未配置的文件类型使用内置解析引擎
    parser_engine_rules: list[OwnKnowledgeParserRule] = Field(default_factory=list)
    # 多模态图像处理：开启后文档内图片与直接上传的图片由视觉模型生成描述入库
    enable_multimodal: bool = False
    vlm_model_id: str = Field(default="", max_length=32)


class OwnKnowledgeBaseOut(BaseModel):
    id: str
    name: str
    description: str = ""
    enabled: bool = True
    kb_type: str = "document"
    kb_type_label: str = "文档类型"
    embedding_model_id: str = ""
    embedding_model: str = ""
    # 是否已具备向量检索条件（有嵌入模型且向量库可用）
    has_vector: bool = False
    chunk_size: int = 600
    chunk_overlap: int = 80
    chunk_strategy: str = "auto"
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = "builtin"
    parser_engine_rules: list[OwnKnowledgeParserRule] = Field(default_factory=list)
    enable_multimodal: bool = False
    vlm_model_id: str = ""
    vlm_model: str = ""
    created_by: str = ""
    document_count: int = 0
    chunk_count: int = 0
    qa_count: int = 0
    created_at: UtcDatetime | None = None
    updated_at: UtcDatetime | None = None


class OwnKnowledgeBaseListOut(BaseModel):
    knowledge_bases: list[OwnKnowledgeBaseOut] = Field(default_factory=list)
    total: int = 0


class OwnKnowledgeDocumentOut(BaseModel):
    id: str
    kb_id: str
    title: str = ""
    filename: str = ""
    content_type: str = ""
    size_bytes: int = 0
    char_count: int = 0
    chunk_count: int = 0
    status: str = "ready"
    error: str = ""
    # indexed | skipped(未配置嵌入模型/向量库) | failed
    vector_status: str = ""
    vector_error: str = ""
    # 入库时实际使用的分块与解析设置
    chunk_size: int = 600
    chunk_overlap: int = 80
    chunk_strategy: str = "auto"
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = "auto"
    # 多模态图像处理命中的图片数量
    image_count: int = 0
    # 原文是否可用于重建知识（网页文档恒为 True，可重新抓取）
    has_file: bool = False
    created_by: str = ""
    created_at: UtcDatetime | None = None

    @field_validator("separators", mode="before")
    @classmethod
    def _default_separators(cls, value: object) -> list[str]:
        # 存量文档列迁移后可能为 NULL，统一回落为空列表（表示使用系统默认分隔符）
        return list(value or [])

    @field_validator("chunk_size", "chunk_overlap", mode="before")
    @classmethod
    def _default_chunk_number(cls, value: object, info: ValidationInfo) -> int:
        if value is None:
            return 600 if info.field_name == "chunk_size" else 80
        return int(value)

    @field_validator("chunk_strategy", "parser_engine", mode="before")
    @classmethod
    def _default_chunk_text(cls, value: object) -> str:
        return str(value) if value else "auto"


class OwnKnowledgeDocumentListOut(BaseModel):
    documents: list[OwnKnowledgeDocumentOut] = Field(default_factory=list)
    total: int = 0


class OwnKnowledgeChunkOut(BaseModel):
    id: str
    doc_id: str
    ordinal: int = 0
    content: str = ""


class OwnKnowledgeChunkListOut(BaseModel):
    doc_id: str
    chunks: list[OwnKnowledgeChunkOut] = Field(default_factory=list)
    total: int = 0


class OwnKnowledgeWebpageIn(BaseModel):
    """网页导入请求：抓取正文后按分块设置切片入库（留空沿用知识库默认值）。"""

    url: str = Field(min_length=1, max_length=2048)
    title: str = Field(default="", max_length=256)
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    chunk_strategy: str = ""
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = ""


class OwnKnowledgeReparseIn(BaseModel):
    """重建知识请求：按新配置重新解析原文并重建切片与向量（留空沿用知识库默认值）。"""

    chunk_size: int | None = None
    chunk_overlap: int | None = None
    chunk_strategy: str = ""
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = ""


class OwnKnowledgeSearchIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    kb_ids: list[str] = Field(default_factory=list)
    top_k: int = Field(default=5, ge=1, le=20)


class OwnKnowledgeHitOut(BaseModel):
    chunk_id: str
    kb_id: str
    doc_id: str
    doc_title: str = ""
    filename: str = ""
    ordinal: int = 0
    content: str = ""
    # 问答类型知识库命中时的问题原文
    question: str = ""
    kb_type: str = "document"
    score: float = 0.0
    raw_score: float = 0.0
    # vector | keyword
    retrieval: str = "keyword"
    matched_terms: list[str] = Field(default_factory=list)


class OwnKnowledgeSearchOut(BaseModel):
    question: str = ""
    hits: list[OwnKnowledgeHitOut] = Field(default_factory=list)
    scanned: int = 0
    elapsed_ms: int = 0
    # vector（全部向量检索）| keyword（全部关键词）| hybrid（混合）
    mode: str = "keyword"
    knowledge_bases: list[dict] = Field(default_factory=list)


class OwnKnowledgeKbTypeOut(BaseModel):
    value: str
    label: str
    description: str


# ---------- 联网搜索 ----------
class WebSearchConfigIn(BaseModel):
    enabled: bool = False
    provider: str = Field(default="bing_rss", max_length=32)
    api_key: str = Field(default="", max_length=512)
    base_url: str = Field(default="", max_length=512)
    proxy_url: str = Field(default="", max_length=512)
    max_results: int = Field(default=5, ge=1, le=10)
    include_date: bool = False
    timeout_s: int = Field(default=20, ge=3, le=120)
    blacklist: list[str] = Field(default_factory=list)


class WebSearchConfigOut(WebSearchConfigIn):
    """api_key 统一返回掩码；has_api_key 表示是否已保存密钥。"""

    api_key: str = ""
    has_api_key: bool = False
    provider_label: str = ""
    configured: bool = False
    updated_at: UtcDatetime | None = None


class WebSearchProviderOut(BaseModel):
    provider: str
    label: str
    free: bool = False
    requires_api_key: bool = False
    requires_base_url: bool = False
    api_url: str = ""
    description: str = ""


class WebSearchTestIn(BaseModel):
    # 未保存时直接使用表单参数测试；api_key/q 留空或为掩码时沿用已保存值
    provider: str = Field(default="bing_rss", max_length=32)
    api_key: str = Field(default="", max_length=512)
    base_url: str = Field(default="", max_length=512)
    proxy_url: str = Field(default="", max_length=512)
    timeout_s: int = Field(default=20, ge=3, le=120)
    max_results: int = Field(default=3, ge=1, le=10)
    query: str = Field(default="", max_length=200)


class WebSearchResultOut(BaseModel):
    title: str = ""
    url: str = ""
    snippet: str = ""
    source: str = ""
    published_at: str = ""


class WebSearchTestOut(BaseModel):
    ok: bool = True
    provider: str = ""
    provider_label: str = ""
    query: str = ""
    latency_ms: int = 0
    total: int = 0
    results: list[WebSearchResultOut] = Field(default_factory=list)
    warning: str = ""


class WebSearchStatusOut(BaseModel):
    """聊天输入框「联网搜索」开关的可用状态。"""

    enabled: bool = False
    # 是否具备开启条件（内置搜索可用，或平台搜索引擎已配置）
    available: bool = False
    # 联网搜索插件当前是否启用（与对话开关双向同步）
    plugin_enabled: bool = False
    # 当前用户是否有插件管理权限（无权限时开关只读）
    can_control: bool = False
    provider: str = ""
    provider_label: str = ""
    configured: bool = False
    max_results: int = 5


class WebSearchStateIn(BaseModel):
    """对话开关 → 联网搜索插件启停。"""

    enabled: bool


class OwnKnowledgeOptionOut(BaseModel):
    """前端下拉/说明用的枚举项：解析引擎、分块策略等。"""

    value: str
    label: str
    description: str = ""
    # 解析引擎支持的扩展名（不含点），用于按文件类型过滤可选项
    file_types: list[str] = Field(default_factory=list)


class OwnKnowledgeVectorOut(BaseModel):
    enabled: bool = False
    ok: bool = False
    url: str = ""
    grpc: str = ""
    message: str = ""


class OwnKnowledgeEmbeddingModelOut(BaseModel):
    id: str
    name: str
    provider: str = ""
    model: str = ""
    is_default: bool = False


class OwnKnowledgeVisionModelOut(BaseModel):
    """可选视觉模型（用于多模态图像描述）。"""

    id: str
    name: str
    provider: str = ""
    model: str = ""
    is_default: bool = False


class OwnKnowledgeMetaOut(BaseModel):
    extensions: list[str] = Field(default_factory=list)
    image_extensions: list[str] = Field(default_factory=list)
    max_size_mb: int = 10
    max_images: int = 20
    chunk_size: int = 600
    chunk_overlap: int = 80
    chunk_strategy: str = "auto"
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = "builtin"
    parser_engine_default: str = "builtin"
    kb_types: list[OwnKnowledgeKbTypeOut] = Field(default_factory=list)
    chunk_strategies: list[OwnKnowledgeOptionOut] = Field(default_factory=list)
    parser_engines: list[OwnKnowledgeOptionOut] = Field(default_factory=list)
    embedding_models: list[OwnKnowledgeEmbeddingModelOut] = Field(default_factory=list)
    vision_models: list[OwnKnowledgeVisionModelOut] = Field(default_factory=list)
    vector: OwnKnowledgeVectorOut = Field(default_factory=OwnKnowledgeVectorOut)


# ---------- 问答类知识库 ----------
class OwnKnowledgeQaIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=4000)


class OwnKnowledgeQaOut(BaseModel):
    id: str
    kb_id: str
    question: str
    answer: str
    created_by: str = ""
    created_at: UtcDatetime | None = None
    updated_at: UtcDatetime | None = None


class OwnKnowledgeQaListOut(BaseModel):
    qa_pairs: list[OwnKnowledgeQaOut] = Field(default_factory=list)
    total: int = 0


# ---------- 个人访问令牌 ----------
class UserTokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    # 令牌权限范围：必须是用户自身已拥有的模块级权限，空表示非法
    permissions: list[str] = Field(default_factory=list)
    # 有效期（天），0 表示长期有效
    expires_in_days: int = Field(default=0, ge=0, le=3650)


class UserTokenOut(ORMModel):
    id: str
    name: str
    token_prefix: str
    permissions: list[str]
    enabled: bool
    expires_at: UtcDatetime | None = None
    last_used_at: UtcDatetime | None = None
    created_at: UtcDatetime | None = None


class UserTokenCreatedOut(BaseModel):
    """创建令牌响应：明文只在这一次返回。"""

    token: str
    item: UserTokenOut


# ---------- 智能体生成与发布 ----------
class AgentMcpIn(BaseModel):
    """生成智能体时顺带接入的平台 MCP 服务。"""

    name: str | None = Field(default=None, max_length=32)
    url: str = Field(min_length=8, max_length=512)
    token: str = Field(default="", max_length=512)


class AgentGenerateIn(BaseModel):
    prompt: str = Field(min_length=2, max_length=2000)
    mcp: AgentMcpIn | None = None
    # 智能体运行模型；为空表示跟随平台默认模型
    model_config_id: str | None = None
    # 能力智能预判：用户在确认前已预选的插件 / 技能 / 知识库
    plugin_ids: list[str] = Field(default_factory=list)
    skill_ids: list[str] = Field(default_factory=list)
    kb_dataset_id: str | None = None


class AgentGenerateOut(BaseModel):
    config: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)


# ---------- 配置工作台的 AI 能力（当前 Mock，接口协议保持不变） ----------
class AgentCopilotConfigIn(BaseModel):
    """以完整配置作为 AI 推演上下文。"""

    config: dict[str, Any] = Field(default_factory=dict)


class AgentInstructionIn(AgentCopilotConfigIn):
    instruction: str = Field(min_length=1, max_length=500)


class AgentInstructionOut(BaseModel):
    reply: str
    patch: dict[str, Any] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    generated_by: str = "mock"


class AgentConflictItem(BaseModel):
    id: str
    severity: str
    target: str
    target_label: str = ""
    title: str
    detail: str
    suggestion: str = ""
    fix: dict[str, Any] = Field(default_factory=dict)


class AgentConflictOut(BaseModel):
    conflicts: list[AgentConflictItem] = Field(default_factory=list)
    checked_at: str = ""
    generated_by: str = "mock"


class AgentSandboxIn(AgentCopilotConfigIn):
    question: str = Field(default="", max_length=500)


class AgentSandboxOut(BaseModel):
    reply: str
    latency_ms: int = 0
    tokens: int = 0
    model: str = "copilot-mock"


class AgentCreateIn(BaseModel):
    """创建智能体：config 为生成页确认后的结构化配置。"""

    config: dict[str, Any]


class AgentDeploymentOut(ORMModel):
    agent_id: str
    preset_id: str
    name: str
    description: str
    enabled: bool
    # 仅登录用户可见；Widget 嵌入代码只使用 widget_token
    api_key: str
    widget_token: str
    appearance: dict[str, Any] = Field(default_factory=dict)
    allowed_origins: list[str] = Field(default_factory=list)
    rate_limit_per_minute: int = 0
    access_mode: str = "workspace"
    # 是否允许联网搜索 / 终端出网（智能体级别配置）
    web_search: bool = False
    current_version_id: str | None = None
    canary_version_id: str | None = None
    canary_percent: int = 0
    call_count: int = 0
    message_count: int = 0
    last_used_at: UtcDatetime | None = None
    created_at: UtcDatetime | None = None
    # 创建者账号（列表展示「谁生成的」）
    created_by: str | None = None
    # 关联预设信息（便于列表直接展示能力标签）
    preset_name: str = ""
    preset_mode: str = "standard"
    preset_kb_name: str | None = None


class AgentCreatedOut(BaseModel):
    preset_id: str
    deployment: AgentDeploymentOut


class AgentUpdateIn(BaseModel):
    """更新智能体：外观/安全字段与底层预设配置都可选。"""

    name: str | None = None
    description: str | None = None
    enabled: bool | None = None
    appearance: dict[str, Any] | None = None
    allowed_origins: list[str] | None = None
    # 每个来源 IP 每分钟最大请求数；0 表示不限制
    rate_limit_per_minute: int | None = None
    # 运行权限预设：readonly / workspace / full
    access_mode: str | None = None
    # 是否允许联网搜索 / 终端出网
    web_search: bool | None = None
    # 底层 Preset 配置
    system_prompt: str | None = None
    mode: str | None = None
    mcp_server_ids: list[str] | None = None
    plugin_ids: list[str] | None = None
    skill_ids: list[str] | None = None
    kb_dataset_id: str | None = None
    kb_dataset_name: str | None = None
    # 绑定的运行模型；显式传 null 表示跟随平台默认
    model_config_id: str | None = None
    suggest_enabled: bool | None = None
    citation_enabled: bool | None = None


class AgentSecretOut(BaseModel):
    """凭证轮换结果：仅返回本次新生成的凭证。"""

    kind: Literal["api", "widget"]
    value: str


class AgentStatsItem(BaseModel):
    date: str
    total: int
    success: int
    failed: int
    tokens: int = 0
    avg_latency_ms: int = 0


class AgentStatsOut(BaseModel):
    call_count: int = 0
    message_count: int = 0
    last_used_at: UtcDatetime | None = None
    today_calls: int = 0
    success_rate: float = 0.0
    total_tokens: int = 0
    avg_latency_ms: int = 0
    satisfaction_rate: float = 0.0
    feedback_up: int = 0
    feedback_down: int = 0
    # 近 7 天高频问题 TOP3（按完全相同问题聚合）
    top_questions: list[str] = Field(default_factory=list)
    series: list[AgentStatsItem] = Field(default_factory=list)


class AgentCallItem(BaseModel):
    id: str
    session_id: str
    channel: str
    status: str
    latency_ms: int
    tokens: int = 0
    question: str = ""
    created_at: UtcDatetime


class AgentFeedbackIn(BaseModel):
    session_id: str = ""
    message_id: str = ""
    rating: Literal[1, -1]
    # 点踩原因（选填）
    reason: str = Field(default="", max_length=200)


class AgentVersionOut(BaseModel):
    id: str
    agent_id: str
    label: str
    created_by: str = ""
    created_at: UtcDatetime | None = None


class AgentCanaryIn(BaseModel):
    version_id: str | None = None
    percent: int = 0


class PublicChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    session_id: str | None = None
    stream: bool = False
    # 调用方用户标识/名称：用于个性化问答（Widget 可传入）
    user_id: str | None = None
    user_name: str | None = None


class PublicChatOut(BaseModel):
    session_id: str
    content: str
    finish_reason: str | None = None
    duration_ms: int = 0
