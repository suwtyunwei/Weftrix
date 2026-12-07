"""SQLAlchemy 数据模型。

前后端角色边界：所有状态只由后端持久化，前端仅通过 API 读写。
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> str:
    return uuid.uuid4().hex


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    """平台用户：登录认证（密码 PBKDF2 加盐哈希存储）。

    auth_source=local 走本地密码校验；auth_source=ldap 由 LDAP 目录认证，
    本地仅保留账号记录用于授权与会话归属。
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    salt: Mapped[str] = mapped_column(String(32))
    auth_source: Mapped[str] = mapped_column(String(16), default="local", nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), default="")
    # 手机号：绑定后可使用短信验证码登录（空表示未绑定）
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    # LDAP 同步字段（local 用户可为空）
    mail: Mapped[str] = mapped_column(String(256), default="")
    department: Mapped[str] = mapped_column(String(256), default="")
    ldap_dn: Mapped[str] = mapped_column(String(512), default="")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Role(Base):
    """RBAC 角色：permissions 存权限码列表，"*" 表示超级管理员（拥有全部权限）。"""

    __tablename__ = "roles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str] = mapped_column(String(256), default="")
    permissions: Mapped[list] = mapped_column(JSON, default=list)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class UserRole(Base):
    """用户与角色的多对多关联。"""

    __tablename__ = "user_roles"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id"), primary_key=True)


class LdapConfig(Base):
    """LDAP 接入配置（单例行，id 固定为 default）。"""

    __tablename__ = "ldap_config"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    server_url: Mapped[str] = mapped_column(String(256), default="")
    bind_dn: Mapped[str] = mapped_column(String(256), default="")
    bind_password: Mapped[str] = mapped_column(String(256), default="")
    base_dn: Mapped[str] = mapped_column(String(256), default="")
    user_search_base: Mapped[str] = mapped_column(String(256), default="")
    user_filter: Mapped[str] = mapped_column(String(256), default="(cn={username})")
    # 直接拼接用户 DN（留空则按 user_filter 检索）
    user_dn_template: Mapped[str] = mapped_column(String(256), default="")
    use_starttls: Mapped[bool] = mapped_column(Boolean, default=False)
    connect_timeout: Mapped[int] = mapped_column(Integer, default=5)
    default_role_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    auto_create_user: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class OidcConfig(Base):
    """OIDC / Keycloak 单点登录配置。

    只保留 Keycloak 直连所需字段，端点一律由 Issuer 自动发现，
    不再单独维护授权/令牌/userinfo/jwks 等地址。
    """

    __tablename__ = "oidc_config"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # OIDC Issuer，如 https://keycloak.example.com/realms/master
    issuer_url: Mapped[str] = mapped_column(String(512), default="")
    # 退出登录地址，如 Issuer + /protocol/openid-connect/logout
    logout_url: Mapped[str] = mapped_column(String(512), default="")
    # 客户端凭据
    client_id: Mapped[str] = mapped_column(String(128), default="")
    client_secret: Mapped[str] = mapped_column(String(512), default="")
    # 回调地址，如 https://aiops.example.com/api/auth/oidc/callback
    redirect_uri: Mapped[str] = mapped_column(String(512), default="")
    # 授权范围，空格分隔
    scope: Mapped[str] = mapped_column(String(128), default="openid profile email")
    # 用户名字段（从 userinfo 或 id_token 中提取）
    username_claim: Mapped[str] = mapped_column(String(64), default="preferred_username")
    # 显示名字段
    display_name_claim: Mapped[str] = mapped_column(String(64), default="name")
    # 登录页单点登录按钮文案
    login_button_text: Mapped[str] = mapped_column(String(64), default="一键单点登录")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ModelConfig(Base):
    """模型配置：对应 dsh SDK 的 provider/model/reasoning_effort/max_tokens 等初始化参数。"""

    __tablename__ = "model_configs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    provider: Mapped[str] = mapped_column(String(64), default="deepseek-official")
    model: Mapped[str] = mapped_column(String(128), default="deepseek-v4-flash")
    base_url: Mapped[str | None] = mapped_column(String(256), nullable=True)
    api_key: Mapped[str | None] = mapped_column(String(256), nullable=True)
    reasoning_effort: Mapped[str | None] = mapped_column(String(16), nullable=True)  # low/medium/high/max
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Preset(Base):
    """Preset：预设系统提示词，随会话下发。mode 区分通用/运维/大数据场景。"""

    __tablename__ = "presets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str] = mapped_column(String(256), default="")
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    mode: Mapped[str] = mapped_column(String(16), default="standard")  # standard | aiops | creator | plugin | coding
    # 该 Preset 启用的 MCP 服务器 id 列表；NULL 表示不限制（继承全部已启用服务器）
    mcp_server_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # 该 Preset 启用的插件 id 列表；NULL 表示不限制（继承全部已启用插件），[]=不启用
    plugin_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # 绑定的技能 id 列表；NULL / [] 表示不绑定任何技能（未绑定预设不受技能影响）
    skill_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # 绑定的知识库（数据集）id / 名称；NULL 表示不绑定，kb_search 将拒绝检索
    kb_dataset_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    kb_dataset_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    # 是否为该预设启用「对话问题推荐」（平台开关也需同时开启才生效）
    suggest_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 输出来源引用：绑定知识库时，回答是否要求模型标注来源并落库 kb_sources
    citation_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # 该智能体运行时使用的模型；NULL 表示跟随会话选择 / 平台默认模型
    model_config_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # 版本快照/灰度产生的内部预设：不在平台预设列表中展示
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 预设来源：default=平台/手动创建，studio=智能体工坊自动生成
    origin: Mapped[str] = mapped_column(String(16), default="default", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class McpServer(Base):
    """MCP 客户端配置：一条记录对应 dsh-mcp-client 的一条服务器配置项。"""

    __tablename__ = "mcp_servers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(32), unique=True)  # serverName: [A-Za-z0-9_-]{1,32}
    transport: Mapped[str] = mapped_column(String(16))  # stdio | streamable-http
    # stdio 字段
    command: Mapped[str | None] = mapped_column(String(128), nullable=True)
    args: Mapped[list | None] = mapped_column(JSON, nullable=True)
    env: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    cwd: Mapped[str | None] = mapped_column(String(256), nullable=True)
    # streamable-http 字段
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    headers: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # 通用
    tool_call_timeout_ms: Mapped[int] = mapped_column(Integer, default=60000)
    fail_on_startup_error: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PlatformMcpAuth(Base):
    """平台自身 MCP Server（/platform/mcp）的访问令牌配置（单例行，id 固定 default）。

    token_enabled=False 时 /platform/mcp 免鉴权（内网默认）；开启后外部 MCP 客户端
    必须携带令牌（Authorization: Bearer <token> / X-MCP-Token / ?token=）才能访问。
    access_token 在开启时随机生成，可随时重新生成以轮换。
    """

    __tablename__ = "platform_mcp_auth"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    token_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    access_token: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class UserToken(Base):
    """个人访问令牌：用户在「个人中心」自助创建，用于调用平台 API 与 MCP Server。

    明文只在创建时返回一次，数据库仅保存 SHA-256 摘要；permissions 为该令牌
    的权限子集，实际生效权限 = 用户角色权限 ∩ 令牌范围，因此令牌不会越权。
    """

    __tablename__ = "user_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    username: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(64), default="")
    # 令牌摘要（sha256 十六进制）与用于列表展示的前缀，均不含明文
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    token_prefix: Mapped[str] = mapped_column(String(32), default="")
    permissions: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Plugin(Base):
    """插件：能力扩展包。

    - kind=prompt：向系统提示词追加指令（第三方指令包 / 自研技能）
    - kind=tool：声明可被模型调用的 HTTP 工具（请求模板由插件清单给出）
    插件是否生效由 Preset.plugin_ids 决定，未在 Preset 中启用则不注入。
    """

    __tablename__ = "plugins"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    key: Mapped[str] = mapped_column(String(64), unique=True)  # 插件标识，工具名命名空间
    name: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    author: Mapped[str] = mapped_column(String(64), default="")
    description: Mapped[str] = mapped_column(String(512), default="")
    kind: Mapped[str] = mapped_column(String(16), default="prompt")  # prompt | tool
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    tools: Mapped[list] = mapped_column(JSON, default=list)
    # 插件贡献的前端 UI 声明（routes / settingsTabs），由 /api/plugins/ui-manifest 聚合下发
    ui: Mapped[dict] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(16), default="local")  # local(自研) | upload(第三方) | builtin(平台内置) | cordis-market(插件市场)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    installed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    @property
    def origin(self) -> str:
        """来源分类：builtin(平台内置) / market(插件市场) / local(自研或第三方)。"""
        if self.source == "builtin":
            return "builtin"
        if self.source == "cordis-market":
            return "market"
        return "local"


class Skill(Base):
    """技能：可复用的行为指令包，绑定到 Agent 预设后随会话注入系统提示词。

    与插件（Plugin）的区别：技能只承载「怎么做」的指令文本（触发条件、
    步骤、输出要求），不声明工具；因此可在 Chat / Agent 两种模式下统一生效。
    生效范围完全由 Preset.skill_ids 决定：未绑定技能的预设不受任何影响。
    """

    __tablename__ = "skills"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str] = mapped_column(String(256), default="")
    # 技能指令正文：注入到绑定预设的系统提示词中
    instruction: Mapped[str] = mapped_column(Text, default="")
    # 停用后即使仍被预设绑定也不注入
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 来源：manual=页面手工创建，zip=上传技能包
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    # 上传的技能包原始文件名（仅 source=zip）
    package_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 技能包内的文件清单（相对路径，仅 source=zip），用于前端展示
    files: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # 开发者：创建 / 上传技能的用户名（历史数据为空）
    author: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class ChatSession(Base):
    """聊天会话：对应 dsh 的一个 session_id。"""

    __tablename__ = "chat_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(128), default="新会话")
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # 归属用户（username）
    model_config_id: Mapped[str | None] = mapped_column(ForeignKey("model_configs.id"), nullable=True)
    preset_id: Mapped[str | None] = mapped_column(ForeignKey("presets.id"), nullable=True)
    # 会话绑定的工作区目录（相对 settings.workspace）；NULL 表示默认会话目录
    workspace_dir: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # 是否置顶：置顶会话在列表中优先展示
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 是否归档：归档后从侧边栏/历史列表隐藏，可在「会话归档管理」中恢复
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    messages: Mapped[list[Message]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="Message.created_at"
    )


class Message(Base):
    """消息：content_blocks 与 dsh 内容块数组结构一致（text/image/file）。"""

    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))  # user | assistant | system
    content_blocks: Mapped[list] = mapped_column(JSON, default=list)
    # 助手回复耗时（毫秒）：由 run_manager 落库时写入，前端用于展示「耗时」
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 本轮累计 token 用量：run_manager 汇总所有 turn/usage 后写入，前端展示「共消耗」
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


class TraceEvent(Base):
    """轨迹事件：持久化 dsh run 的 notifications/events，供轨迹页回放。"""

    __tablename__ = "trace_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(32), index=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    seq: Mapped[int] = mapped_column(Integer)  # run 内单调递增序号
    event_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ScheduledTask(Base):
    """定时任务：按「周期 / 按间隔 / 单次」自动执行提示词。

    - schedule_type=daily：每天在 daily_time（本地时间 HH:MM）执行；
    - schedule_type=interval：每 interval_minutes 分钟执行一次；
    - schedule_type=once：在 run_at 指定的时刻执行一次，执行后自动暂停；
    - valid_until（YYYY-MM-DD）为可选有效期，过期后不再调度；
    - enabled=False 表示已暂停，可随时恢复。
    """

    __tablename__ = "scheduled_tasks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    prompt: Mapped[str] = mapped_column(Text, default="")
    # 执行时使用的模型与「召唤专家」（Agent 预设）；为空则回退全局激活项
    model_config_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_configs.id"), nullable=True
    )
    preset_id: Mapped[str | None] = mapped_column(ForeignKey("presets.id"), nullable=True)
    # 任务额外绑定的技能 id（在预设技能之外追加注入）
    skill_ids: Mapped[list] = mapped_column(JSON, default=list)
    schedule_type: Mapped[str] = mapped_column(String(16), default="daily")  # daily | interval | once
    daily_time: Mapped[str] = mapped_column(String(5), default="09:00")
    interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[str | None] = mapped_column(String(10), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str] = mapped_column(String(16), default="")
    last_result: Mapped[str] = mapped_column(Text, default="")
    last_session_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class AgentTeamConfig(Base):
    """多 Agent 协作全局配置（单例行，id 固定为 default）。

    默认关闭；trigger=command 时仅在消息以 /team 或 /agent-teams 开头才进入协作。
    roles 为空表示使用 agent_team 模块的内置默认角色。
    """

    __tablename__ = "agent_team_config"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), default="command", nullable=False)
    max_members: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    max_parallel: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    max_tasks: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    # auto(模型优先) | model | template | fast(两步模板，跳过规划模型)；新装默认自动协作
    planning_mode: Mapped[str] = mapped_column(String(16), default="auto", nullable=False)
    task_timeout_s: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    # 质量门禁：开启后 3 人及以上团队按 分析→实现→验证→审查→集成 五阶段编排
    quality_gate: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 成员使用的模型配置；None 表示跟随会话模型（0.1.0 兼容字段，作为团队模型）
    member_model_config_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # 任务级智能路由策略：quality（质量优先）/ speed（速度优先）/ cost（成本优先）
    routing_strategy: Mapped[str] = mapped_column(
        String(16), default="quality", nullable=False
    )
    # 模型故障切换：开启后主模型可恢复错误会按顺序切换备用模型
    failover_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 备用模型配置 id 列表（有序，可跨 Provider）
    failover_model_ids: Mapped[list] = mapped_column(JSON, default=list)
    # 同一模型的可重试次数（仅针对超时/限流/5xx 等可恢复错误）
    failover_retries: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # 单次调用的额外超时（秒）；0 表示沿用任务超时
    failover_timeout_s: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    roles: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class KnowledgeBaseConfig(Base):
    """知识库对接配置（单例行，id 固定 default）。

    支持 RAGFlow / Dify / WeKnora 三类外部知识库；同一时刻只启用一套连接。
    api_key 仅存库、不回显明文，接口层统一返回掩码。
    """

    __tablename__ = "knowledge_base_config"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    provider: Mapped[str] = mapped_column(String(16), default="ragflow", nullable=False)
    base_url: Mapped[str] = mapped_column(String(512), default="")
    api_key: Mapped[str] = mapped_column(String(512), default="")
    dataset_id: Mapped[str] = mapped_column(String(128), default="")
    dataset_name: Mapped[str] = mapped_column(String(256), default="")
    top_k: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    score_threshold: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    timeout_s: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class ThirdPartyKnowledgeBase(Base):
    """第三方知识库连接：一条记录对应一个外部知识库（RAGFlow / Dify / WeKnora）。

    与历史单例 ``KnowledgeBaseConfig`` 的区别：支持同时保存多个连接，
    每个连接有自己的服务地址、密钥与数据集；Agent 预设通过
    ``kb_dataset_id = "tp:<id>"`` 绑定到具体连接。
    api_key 仅存库、接口统一返回掩码。
    """

    __tablename__ = "third_party_knowledge_bases"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    # 展示名称（为空时回退到数据集名称 / 服务商名称）
    name: Mapped[str] = mapped_column(String(128), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(16), default="auto", nullable=False)
    base_url: Mapped[str] = mapped_column(String(512), default="")
    api_key: Mapped[str] = mapped_column(String(512), default="")
    dataset_id: Mapped[str] = mapped_column(String(128), default="")
    dataset_name: Mapped[str] = mapped_column(String(256), default="")
    top_k: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    score_threshold: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    timeout_s: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class WebSearchConfig(Base):
    """联网搜索配置（单例行，id 固定 default）。

    引擎实现参考 WeKnora：provider 对应一种搜索引擎，api_key 仅存库不回显；
    blacklist 为域名黑名单（含子域），检索结果按 URL 去重后截断到 max_results。
    """

    __tablename__ = "web_search_config"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), default="bing_rss", nullable=False)
    api_key: Mapped[str] = mapped_column(String(512), default="")
    base_url: Mapped[str] = mapped_column(String(512), default="")
    proxy_url: Mapped[str] = mapped_column(String(512), default="")
    max_results: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    include_date: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    timeout_s: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    blacklist: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class AgentTeamRun(Base):
    """一次多 Agent 协作运行的快照：state 供团队面板实时/历史恢复。"""

    __tablename__ = "agent_team_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(32), index=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    goal: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="running")
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class MemorySetting(Base):
    """平台级记忆运行策略（单例行，id 固定 default）。默认关闭。

    该表只允许平台管理员通过 /api/memory/policy 修改；普通用户的个人偏好
    存放在 memory_user_settings，避免普通用户通过全局接口影响其他账号。
    """

    __tablename__ = "memory_settings"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 是否允许从用户消息中自动提取偏好/事实（关闭后仅能手动添加）
    auto_capture: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 兼容旧字段：默认注入条数上限；新逻辑由 max_recall/token_budget 控制
    inject_limit: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    # rules=仅规则；hybrid=规则 + LLM 辅助（默认）
    auto_extract_mode: Mapped[str] = mapped_column(
        String(16), default="hybrid", nullable=False
    )
    # 是否允许后台自动整理（语义去重/合并）
    auto_organize: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # never=全部直接生效；low_confidence=低可信/冲突进审核；all=全部待审核
    review_policy: Mapped[str] = mapped_column(
        String(16), default="low_confidence", nullable=False
    )
    review_threshold: Mapped[float] = mapped_column(Float, default=0.6, nullable=False)
    # keyword / embedding / hybrid（默认 hybrid，失败自动降级关键词）
    retrieval_mode: Mapped[str] = mapped_column(
        String(16), default="hybrid", nullable=False
    )
    # 单轮记忆注入的 Token 预算与召回保护上限
    token_budget: Mapped[int] = mapped_column(Integer, default=800, nullable=False)
    max_recall: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    score_threshold: Mapped[float] = mapped_column(Float, default=0.15, nullable=False)
    # user=仅个人；agent=允许 Agent 专属记忆；team=允许团队共享记忆
    permission_scope: Mapped[str] = mapped_column(
        String(16), default="user", nullable=False
    )
    # 记忆有效期（天），0 表示不过期；到期自动归档
    lifecycle_days: Mapped[int] = mapped_column(Integer, default=180, nullable=False)
    # 可选：LLM 提取与向量化使用的模型配置 id（空=运行时模型/自动选择嵌入模型）
    extraction_model_id: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    embedding_model_id: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class MemoryItem(Base):
    """长期记忆条目：按用户隔离，支持四类记忆与生命周期。

    memory_type: user(用户偏好) | episodic(情景) | semantic(知识) | procedural(技能)
    category:    preference | fact | instruction（兼容旧分类）
    source:      manual | auto | import
    status:      pending(待审核) | active(生效) | archived(归档) | rejected(拒绝)
    scope:       user(私有) | agent(Agent 专属) | team(团队共享)
    """

    __tablename__ = "memory_items"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(64), index=True, default="")
    content: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(16), default="fact", nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # 被注入 prompt 的次数，用于后续做记忆热度淘汰参考
    hits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # ---------------- Memory Center 扩展字段 ----------------
    memory_type: Mapped[str] = mapped_column(
        String(16), default="semantic", nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), default="active", nullable=False, index=True
    )
    scope: Mapped[str] = mapped_column(
        String(16), default="user", nullable=False, index=True
    )
    agent_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    team_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    # 重要性 / 可信度 / 是否用户明确表达（0~1）
    importance: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    explicit: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 内容哈希（归一化后），用于数据库层精确去重
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 向量（JSON 数组文本）与生成该向量的模型名
    embedding: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_model: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    # 生命周期
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 冲突/合并/审核
    conflict_with: Mapped[str | None] = mapped_column(String(32), nullable=True)
    merged_into: Mapped[str | None] = mapped_column(String(32), nullable=True)
    review_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # 溯源：产生该记忆的 run / message
    source_ref: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class MemoryUserSetting(Base):
    """用户个人记忆偏好：与平台策略叠加生效，普通用户只能修改自己的配置。"""

    __tablename__ = "memory_user_settings"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    auto_capture: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 个人可收敛平台预算，但不能超过平台策略（服务端取 min）
    token_budget: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_recall: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class MemoryItemVersion(Base):
    """记忆版本历史：编辑、合并、审核等变更前写入快照，支持追溯。"""

    __tablename__ = "memory_item_versions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    item_id: Mapped[str] = mapped_column(String(32), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    change_type: Mapped[str] = mapped_column(String(16), default="edit", nullable=False)
    snapshot: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    changed_by: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class MemoryRetrievalLog(Base):
    """检索调试日志：记录召回、评分、注入与未注入原因，供 Memory Center 展示。"""

    __tablename__ = "memory_retrieval_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    session_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    query: Mapped[str] = mapped_column(Text, default="", nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    token_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    injected_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    recall_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    skipped_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class MemoryExtractionJob(Base):
    """异步记忆提取任务：job_key 唯一，支持重启恢复与幂等。"""

    __tablename__ = "memory_extraction_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    job_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    session_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    model_config_id: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    agent_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # 团队共享记忆归属：仅多 Agent 协作触发的消息才带 team_id
    team_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False, index=True
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SuggestQuestionSetting(Base):
    """对话问题推荐配置（单例行，id 固定 default）。

    enabled 为平台级开关，默认关闭；batch_size 控制每批返回的推荐问题数量。
    推荐问题基于会话绑定知识库的内容（问答对 / 文档标题 / 切片关键词）生成。
    """

    __tablename__ = "suggest_question_settings"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 推荐问题内容来源：kb=根据知识库内容规则生成；model=调用模型基于知识库生成
    source: Mapped[str] = mapped_column(String(16), default="kb", nullable=False)
    batch_size: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class AgentDeployment(Base):
    """已发布智能体：把一个 Agent 预设包装成可对外调用的独立服务。

    与 Preset 的关系是 1:1（一个预设可发布为一个对外智能体）。对外只暴露
    ``agent_id`` 与两套受限凭证：

    - ``api_key``：服务端 / 脚本调用凭证（wxk_ 前缀）；
    - ``widget_token``：网页嵌入 Widget 专用凭证（wwd_ 前缀），仅能访问
      本智能体的公开接口，不能访问平台管理 API。

    ``appearance`` 保存悬浮助手的名称、头像、主色、欢迎语、尺寸与位置；
    ``allowed_origins`` 为域名白名单，为空时不限制来源。
    """

    __tablename__ = "agent_deployments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    # 对外智能体 ID（agent_xxxxxxxx），前端与第三方系统使用
    agent_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    preset_id: Mapped[str] = mapped_column(ForeignKey("presets.id"), index=True)
    name: Mapped[str] = mapped_column(String(64), default="")
    description: Mapped[str] = mapped_column(String(512), default="")
    created_by: Mapped[str] = mapped_column(String(64), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    api_key: Mapped[str] = mapped_column(String(64), unique=True)
    widget_token: Mapped[str] = mapped_column(String(64), unique=True)
    # 悬浮助手外观：assistant_name/avatar/icon/theme_color/welcome/subtitle/position/width/height
    appearance: Mapped[dict] = mapped_column(JSON, default=dict)
    # 域名白名单（不含协议），为空表示不限制
    allowed_origins: Mapped[list] = mapped_column(JSON, default=list)
    # 限流：每个来源 IP 每分钟最大请求数；0 表示不限制
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # 运行权限预设：readonly / workspace / full；对外智能体默认允许工作区写入
    access_mode: Mapped[str] = mapped_column(
        String(16), default="workspace", nullable=False
    )
    # 是否允许联网搜索 / 终端出网：智能体编辑中可单独开启，无需放开完全访问
    web_search: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 当前线上版本 / 灰度版本与流量比例（0-100）
    current_version_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    canary_version_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    canary_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    call_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class AgentCallLog(Base):
    """智能体外部调用日志：用于「调用统计」按天聚合与最近调用记录。"""

    __tablename__ = "agent_call_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    agent_id: Mapped[str] = mapped_column(String(32), index=True)
    session_id: Mapped[str] = mapped_column(String(32), default="")
    # api=服务端调用；widget=网页嵌入助手
    channel: Mapped[str] = mapped_column(String(16), default="api")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    # 本次调用消耗 token（来自运行时 turn/usage 汇总）
    tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # 用户问题摘要（用于按天钻取审计）
    question: Mapped[str] = mapped_column(String(500), default="")
    # ok | error
    status: Mapped[str] = mapped_column(String(16), default="ok")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class AgentFeedback(Base):
    """外部对话满意度反馈：Widget 的点赞/点踩。

    同一会话同一条消息只保留最后一次反馈，统计时按最新记录计算。
    """

    __tablename__ = "agent_feedback"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    agent_id: Mapped[str] = mapped_column(String(32), index=True)
    session_id: Mapped[str] = mapped_column(String(32), default="")
    message_id: Mapped[str] = mapped_column(String(64), default="")
    # 1=点赞；-1=点踩
    rating: Mapped[int] = mapped_column(Integer, default=1)
    # 点踩原因（选填）
    reason: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class AgentVersion(Base):
    """智能体配置版本快照：支持回滚与灰度发布。

    snapshot 保存发布时预设的完整配置；灰度时可物化为隐藏预设
    （runtime_preset_id），新会话按比例路由到该预设。
    """

    __tablename__ = "agent_versions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    agent_id: Mapped[str] = mapped_column(String(32), index=True)
    label: Mapped[str] = mapped_column(String(32), default="v1")
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    runtime_preset_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class ArchiveSetting(Base):
    """会话归档自动维护配置（单例行，id 固定 default）。默认关闭。

    enabled=True 时，超过 inactive_days_threshold 天没有任何消息的会话会被自动归档。
    活跃度判定：以「最后一条消息 created_at」为准；没有消息则回退到会话 created_at。
    """

    __tablename__ = "archive_settings"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    # 是否开启自动归档
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # 未活跃天数阈值：会话最后消息距今天数 >= 此值则归档
    inactive_days_threshold: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class SmsConfig(Base):
    """短信平台配置（单例行，id 固定 default）。

    支持阿里云 / 华为云 / 自定义 Webhook / 调试模式四种通道，
    登录验证码与「测试发送」统一走本配置；密钥只存库不回显。
    """

    __tablename__ = "sms_config"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    # 是否开放「手机验证码登录」（关闭后登录页隐藏该选项卡）
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # debug(本地调试) | webhook(自定义网关) | huawei(华为云) | aliyun(阿里云)
    provider: Mapped[str] = mapped_column(String(16), default="debug", nullable=False)
    # 验证码有效期与重发间隔（秒）
    code_ttl_sec: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    resend_sec: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    # 模板变量名：验证码在模板中的参数名（阿里云/华为云模板变量，默认 code）
    template_param: Mapped[str] = mapped_column(String(32), default="code", nullable=False)

    # ---- 自定义 Webhook ----
    webhook_url: Mapped[str] = mapped_column(String(512), default="")
    webhook_token: Mapped[str] = mapped_column(String(256), default="")

    # ---- 华为云短信 ----
    huawei_app_key: Mapped[str] = mapped_column(String(256), default="")
    huawei_app_secret: Mapped[str] = mapped_column(String(256), default="")
    huawei_app_url: Mapped[str] = mapped_column(
        String(512), default="https://smsapi.cn-north-4.myhuaweicloud.com:443/sms/batchSendSms/v1"
    )
    huawei_sender: Mapped[str] = mapped_column(String(64), default="")  # 国内短信通道号
    huawei_signature: Mapped[str] = mapped_column(String(128), default="")  # 短信签名
    huawei_template_id: Mapped[str] = mapped_column(String(64), default="")

    # ---- 阿里云短信 ----
    aliyun_access_key_id: Mapped[str] = mapped_column(String(256), default="")
    aliyun_access_key_secret: Mapped[str] = mapped_column(String(256), default="")
    aliyun_region: Mapped[str] = mapped_column(String(64), default="cn-hangzhou")
    aliyun_sign_name: Mapped[str] = mapped_column(String(128), default="")
    aliyun_template_code: Mapped[str] = mapped_column(String(64), default="")

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class KnowledgeBase(Base):
    """平台自有知识库：本地文档入库后提供检索，无需外部 RAG 服务。

    kb_type: document(文档类型，上传文档切片) | qa(问答类型，维护问题-答案对)
    向量写入 Weaviate，embedding_model_id 指向本平台的模型配置。
    """

    __tablename__ = "knowledge_bases"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(128), default="")
    description: Mapped[str] = mapped_column(String(512), default="")
    # document | qa
    kb_type: Mapped[str] = mapped_column(String(16), default="document", nullable=False)
    # 向量化使用的嵌入模型（ModelConfig.id / model 名）
    embedding_model_id: Mapped[str] = mapped_column(String(32), default="")
    embedding_model: Mapped[str] = mapped_column(String(128), default="")
    # 是否允许 Agent（kb_search）检索该知识库
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 分块与解析默认配置（参考 WeKnora：知识库级切分参数，上传时可覆盖）
    chunk_size: Mapped[int] = mapped_column(Integer, default=600, nullable=False)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    # auto(按分隔符递归) | fixed(固定长度)
    chunk_strategy: Mapped[str] = mapped_column(String(16), default="auto", nullable=False)
    # 分块分隔符列表，按优先级递归切分
    separators: Mapped[list] = mapped_column(JSON, default=list)
    # auto(自动) | builtin(内置) | deep(PyMuPDF 深度解析)；历史兼容字段
    parser_engine: Mapped[str] = mapped_column(String(16), default="auto", nullable=False)
    # 按文件类型的解析引擎路由规则：[{file_types: ["pdf"], engine: "deep"}]，未配置的类型使用内置解析
    parser_engine_rules: Mapped[list] = mapped_column(JSON, default=list)
    # 多模态图像处理：开启后用视觉模型为图片生成描述并随文档入库
    enable_multimodal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    vlm_model_id: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    vlm_model: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class KnowledgeDocument(Base):
    """自有知识库文档：上传后解析成纯文本再切分入库。"""

    __tablename__ = "knowledge_documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    kb_id: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(256), default="")
    filename: Mapped[str] = mapped_column(String(256), default="")
    content_type: Mapped[str] = mapped_column(String(64), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    # ready(可检索) | failed(解析失败)
    status: Mapped[str] = mapped_column(String(16), default="ready", nullable=False)
    error: Mapped[str] = mapped_column(String(512), default="")
    # 向量索引状态：indexed | skipped(未配置嵌入模型/向量库) | failed
    vector_status: Mapped[str] = mapped_column(String(16), default="")
    vector_error: Mapped[str] = mapped_column(String(512), default="")
    # 入库时实际使用的分块与解析设置（便于回溯检索效果）
    chunk_size: Mapped[int] = mapped_column(Integer, default=600, nullable=False)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    chunk_strategy: Mapped[str] = mapped_column(String(16), default="auto", nullable=False)
    separators: Mapped[list] = mapped_column(JSON, default=list)
    parser_engine: Mapped[str] = mapped_column(String(16), default="auto", nullable=False)
    # 文档内被视觉模型成功描述并入库的图片数量
    image_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    @property
    def has_file(self) -> bool:
        """原文是否可用于重建知识：网页文档恒可重新抓取；普通文档看 kb_files 是否保留原文。"""
        if self.content_type == "text/html" or (self.filename or "").startswith("http"):
            return True
        # 图片文档无文本可重建；避免在模型层 import core 造成循环依赖，这里直接按扩展名判断
        image_suffixes = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
        if Path(self.filename or "").suffix.lower() in image_suffixes:
            return False
        from .config import settings

        suffix = Path(self.filename or "").suffix.lower()
        return (settings.kb_files_dir / f"{self.id}{suffix}").exists()


class KnowledgeChunk(Base):
    """自有知识库切片：检索的最小单位。"""

    __tablename__ = "knowledge_chunks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    kb_id: Mapped[str] = mapped_column(String(32), index=True)
    doc_id: Mapped[str] = mapped_column(String(32), index=True)
    ordinal: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class KnowledgeQaPair(Base):
    """问答类知识库的问答对：问题用于语义召回，答案作为命中内容。"""

    __tablename__ = "knowledge_qa_pairs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    kb_id: Mapped[str] = mapped_column(String(32), index=True)
    question: Mapped[str] = mapped_column(Text, default="")
    answer: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class AuditLog(Base):
    """系统审计：记录登录用户在平台功能上的访问与操作。

    由 HTTP 中间件异步采集（模块 / 动作 / 结果 / 耗时 / IP / UA），
    写库走后台线程批量落库，不阻塞业务接口。
    """

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String(64), index=True, default="")
    module: Mapped[str] = mapped_column(String(32), index=True, default="其他")
    action: Mapped[str] = mapped_column(String(32), default="")
    method: Mapped[str] = mapped_column(String(8), default="GET")
    path: Mapped[str] = mapped_column(String(512), default="")
    query: Mapped[str] = mapped_column(String(512), default="")
    status_code: Mapped[int] = mapped_column(Integer, default=200)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


class RuntimeSetting(Base):
    """平台运行时选择（单行）。

    mode 为空表示跟随环境变量 AIOPS_DSH_RUNTIME_MODE 的默认值；
    界面切换后写入 sdk / local 并优先生效，下一轮对话立即按新模式执行。
    """

    __tablename__ = "runtime_settings"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default="default")
    mode: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
