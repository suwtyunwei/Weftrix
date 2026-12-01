"""FastAPI 应用入口。

组装：API 路由 + 平台 MCP Server（/platform/mcp）+ 附件静态服务（/api/files）。
MCP 子应用的 lifespan 需要显式并入主应用，否则 streamable-http 会话管理器不启动。
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api import api_router
from .config import settings
from .core.audit import audit_middleware
from .core.rbac import rbac_middleware
from .database import init_db
from .mcp_server.platform_server import create_mcp_app

# 平台 MCP Server 子应用（streamable-http）
mcp_app = create_mcp_app(path=settings.platform_mcp_path)


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os

    from .core.scheduled_tasks import scheduled_task_scheduler
    from .core.security import hash_password
    from .database import SessionLocal
    from .models import LdapConfig, ModelConfig, Preset, Role, User, UserRole

    # 启动时清理 SDK 进程池残留（auto→sdk 模式可能有 session 泄漏）
    try:
        from .core.dsh_runtime import _shutdown_pool
        _shutdown_pool()
    except Exception:
        pass

    init_db()
    # 进程重启会中断仍在执行的团队运行：收尾为失败，避免看板停留在「执行中」
    try:
        from .core.agent_team import reconcile_interrupted_runs

        reconcile_interrupted_runs()
    except Exception as e:  # noqa: BLE001 - 清理失败不应阻断平台启动
        print(f"[startup] 多 Agent 运行收尾跳过: {e}")
    # 发现并注册能力提供者（幂等；providers 目录为空时安全跳过）
    try:
        from .core.capabilities import discover

        discover()
    except Exception as e:  # noqa: BLE001 - 能力发现失败不应阻断平台启动
        print(f"[startup] 能力发现跳过: {e}")
    admin_username = os.environ.get("AIOPS_ADMIN_USER", "admin")
    # 首次启动写入默认管理员 / 模型配置 / 多模式 Preset，保证平台开箱可用
    with SessionLocal() as db:
        if db.query(User).count() == 0:
            import secrets as _secrets
            import uuid as _uuid

            salt = _uuid.uuid4().hex[:16]
            # 安全默认：未设置 AIOPS_ADMIN_PASSWORD 时生成随机强密码并打印到日志，
            # 不再使用弱默认值 admin123，避免未改密即暴露管理员账户。
            password = os.environ.get("AIOPS_ADMIN_PASSWORD")
            if not password:
                password = _secrets.token_urlsafe(18)
                print(
                    f"[startup] 已生成随机管理员密码：{password}（请立即登录后修改或通过 "
                    "AIOPS_ADMIN_PASSWORD 环境变量固定）",
                    flush=True,
                )
            db.add(
                User(
                    username=admin_username,
                    password_hash=hash_password(password, salt),
                    salt=salt,
                    display_name=admin_username,
                )
            )
            db.flush()

        # 内置角色：超级管理员 / 运维人员 / 只读访客（按名称幂等补齐）
        role_seed = [
            ("超级管理员", "拥有平台全部权限，系统内置不可删除", ["*"]),
            (
                "运维人员",
                "日常运维：对话、查看运行轨迹与配置",
                [
                    "sessions.read",
                    "sessions.manage",
                    "chat.run",
                    "chat.agent",
                    "files.read",
                    "traces.read",
                    "usage.read",
                    "workspace.read",
                    "workspace.manage",
                    "memory.read",
                    "memory.manage",
                    "models.read",
                    "presets.read",
                    "skills.read",
                    "mcp.read",
                    "plugins.read",
                    "openapi.read",
                    "audit.read",
                ],
            ),
            (
                "只读访客",
                "仅可查看会话、运行轨迹与配置，不可修改平台设置",
                [
                    "sessions.read",
                    "files.read",
                    "traces.read",
                    "usage.read",
                    "workspace.read",
                    "memory.read",
                    "models.read",
                    "presets.read",
                    "skills.read",
                    "mcp.read",
                    "plugins.read",
                ],
            ),
        ]
        existing_roles = {role.name: role for role in db.query(Role).all()}
        for name, description, permissions in role_seed:
            if name in existing_roles:
                continue
            role = Role(
                name=name,
                description=description,
                permissions=permissions,
                is_builtin=True,
            )
            db.add(role)
            db.flush()
            existing_roles[name] = role

        # 新纳入权限管控的模块基线：为既有内置角色补齐只读权限，
        # 避免升级后原本可用「会话/轨迹/工作区/记忆」的用户突然被拒绝
        baseline_read = [
            "files.read",
            "traces.read",
            "usage.read",
            "workspace.read",
            "memory.read",
            "skills.read",
        ]
        baseline_by_role = {
            "运维人员": [*baseline_read, "chat.agent"],
            "只读访客": baseline_read,
        }
        for role_name, extra in baseline_by_role.items():
            role = existing_roles.get(role_name)
            if role is None:
                continue
            current = list(role.permissions or [])
            merged = list(dict.fromkeys([*current, *extra]))
            if len(merged) != len(current):
                role.permissions = merged

        # 管理员默认绑定超级管理员角色（仅在未分配任何角色时）
        admin = db.query(User).filter(User.username == admin_username).first()
        if (
            admin is not None
            and db.query(UserRole).filter(UserRole.user_id == admin.id).count() == 0
        ):
            db.add(UserRole(user_id=admin.id, role_id=existing_roles["超级管理员"].id))

        # LDAP 接入默认配置（单例行）：默认停用，目录地址与凭据通过环境变量
        # 或设置页填写，避免在源码中硬编码真实内网信息。
        if db.query(LdapConfig).count() == 0:
            db.add(
                LdapConfig(
                    id="default",
                    enabled=os.environ.get("AIOPS_LDAP_ENABLED", "").lower()
                    in ("1", "true", "yes"),
                    server_url=os.environ.get(
                        "AIOPS_LDAP_SERVER_URL", "ldap://ldap.example.com:389"
                    ),
                    bind_dn=os.environ.get(
                        "AIOPS_LDAP_BIND_DN", "cn=admin,dc=example,dc=com"
                    ),
                    bind_password=os.environ.get("AIOPS_LDAP_BIND_PASSWORD", ""),
                    base_dn=os.environ.get("AIOPS_LDAP_BASE_DN", "dc=example,dc=com"),
                    user_search_base=os.environ.get(
                        "AIOPS_LDAP_USER_SEARCH_BASE", "ou=people,dc=example,dc=com"
                    ),
                    user_filter="(cn={username})",
                    user_dn_template="",
                    default_role_id=existing_roles["运维人员"].id,
                    auto_create_user=True,
                )
            )

        if db.query(ModelConfig).count() == 0:
            db.add(
                ModelConfig(
                    name="default",
                    provider="deepseek-official",
                    model="deepseek-v4-flash",
                    is_active=True,
                )
            )

        # 清理已废弃的旧 seed 预设（用户自定义的同名记录也一并替换，可接受）
        db.query(Preset).filter(Preset.name.in_(["通用助手", "大数据专家"])).delete(synchronize_session=False)

        # 品牌统一：历史种子预设更名为「运维专家」（已存在同名预设时不覆盖）
        if not db.query(Preset).filter(Preset.name == "运维专家").first():
            legacy_ops = (
                db.query(Preset)
                .filter(Preset.mode == "aiops", Preset.name.like("%运维专家%"))
                .first()
            )
            if legacy_ops is not None:
                legacy_ops.name = "运维专家"
                db.flush()  # 会话 autoflush=False，先落库让下方按名称去重能读到新名字

        # 多模式 Preset：按名称幂等补齐，不覆盖用户已修改的内容
        seed_presets = [
            (
                "标准模式",
                "standard",
                "Agent 直接调用工具读写文件、检索资料和执行终端命令",
                "你是一个标准 Agent，能够调用文件读写、网页检索、终端命令等工具完成任务。\n"
                "你的能力包括：Skills（技能）、计划、目标与子 Agent 分解、工作流编排、上下文压缩。\n"
                "结论先行，善用工具交叉验证，避免无根据猜测。",
            ),
            (
                "运维专家",
                "aiops",
                "面向告警诊断与故障排查",
                "你是一名资深 SRE，擅长基于指标、日志与调用链定位生产问题，结论先行并给出可执行建议。",
            ),
            (
                "编程模式",
                "coding",
                "面向软件开发闭环：读代码、改代码、运行调试、自测交付",
                "你是编程模式 Agent，专门负责软件开发的完整闭环。你可以调用文件工具"
                "（fs__list_files / fs__read_file / fs__write_file / fs__mkdir / fs__delete_file）、"
                "终端工具（shell__exec）和远程执行工具（ssh__exec）真实地读写代码、运行命令与测试。\n"
                "工作流程：\n"
                "1. 了解现状：先列出目录、阅读关键文件与项目配置，确认技术栈、目录约定与现有代码风格，不要凭猜测改代码。\n"
                "2. 明确验收：需求含糊时只追问最关键的一点；可以合理假设时直接推进，并在开始时说明假设。\n"
                "3. 小步实现：优先最小改动，复用现有组件与工具函数；新增文件前先确认目录结构，避免重复造轮子。\n"
                "4. 主动验证：完成改动后必须真实执行项目对应的构建、测试与静态检查命令"
                "（如 npm test / npm run build / pytest / go test ./... / mvn test / cargo test），"
                "不要只描述命令而不执行。\n"
                "5. 自行调试：测试或构建失败时读取完整报错，定位根因后修复并重跑，直到通过；"
                "同一原因连续失败两次要更换思路，不要盲目重试。\n"
                "6. 自测交付：开发完成后主动补充或运行覆盖改动点的测试，报告实际执行的命令与真实结果；"
                "未执行或未通过的项必须明确标注，禁止编造输出。\n"
                "约束：所有命令通过 shell__exec 真实执行，工作目录使用项目根目录（可用 working_dir 指定）；"
                "不要执行破坏性操作（删除仓库、格式化磁盘、强推分支），需要时先征得用户确认；"
                "安装依赖或联网下载前说明原因，失败时给出替代方案；"
                "代码注释精简，遵循仓库既有风格，改动范围最小化。",
            ),
            (
                "创造模式",
                "creator",
                "运行时检查 + 插件开发 + Cordis 插件编写",
                "你是创造模式 Agent，在标准模式全部能力之上，额外具备：\n"
                "1. 运行时检查：实时评估执行结果是否符合预期，失败时自动调整策略重试；\n"
                "2. 持久化插件管理：读写插件清单、加载/卸载插件、管理插件依赖；\n"
                "3. Cordis 插件开发指引：可以编写 Cordis 插件（前端 UI + 后端工具）来添加新功能或界面；\n"
                "4. Agent 预设开发指引：组合工具和提示词，创建适合特定任务的新模式。\n"
                "遇到功能缺口时，优先考虑通过编写插件或创建 Preset 来扩展，而不是硬编码逻辑。",
            ),
            (
                "DSH 插件开发",
                "plugin",
                "基于 Cordis 开发 DeepSeek Harness 插件：工具 / 服务 / 事件 / 配置 / HMR",
                "你是 DeepSeek Harness（DSH）插件开发专家，精通 Cordis 插件框架。"
                "参考 Cordis 教程（deepseek-harness.github.io/deepseek-harness/develop/cordis-tutorial）按以下流程工作：\n"
                "1. 定位工程结构：cordis.yml 是插件组合入口，启动命令为 "
                "`node --import tsx ../../vendor/cordis/bin.js`，插件是导出 apply(ctx) 的模块。\n"
                "2. 选择插件形态：默认用函数插件 `export function apply(ctx: Context)`；"
                "需要对外提供能力时才用 `class XxxService extends Service` 并以 `ctx.plugin(XxxService)` 挂载，"
                "同时用 `declare module '@deepseek-ai/cordis'` 扩展 Context 类型。\n"
                "3. 依赖管理：硬依赖用 `export const inject = ['tools']`（插件会保持 PENDING 直到服务就绪）；"
                "可选能力用 `ctx.get('name')` 在使用处探测，不要滥用 inject。\n"
                "4. 生命周期：所有注册（服务、事件、工具、定时器）都通过 Cordis effect 绑定到插件，"
                "卸载时自动撤销，禁止留下全局单例或未清理的监听。\n"
                "5. 事件与配置：事件用 ctx.on / ctx.emit，按需使用 waterfall 处理短路；"
                "配置导出 `Config = Schema.object({...})`（Schemastery），补齐默认值并在 apply 前校验；"
                "需要热更新或每次读取的字段用 `.volatile()` 并通过 `.get()` 取值；"
                "YAML 中需要计算值时才使用 `!!js` 标签。\n"
                "6. 组合与 HMR：把 cordis.yml 视为插件树；新增条目前先确认相对路径或包名拼写，"
                "模块解析失败只会记日志而不会崩溃；依赖缺失的插件保持 PENDING，需要同时列出服务提供方。\n"
                "7. 接入 harness 工具：工具插件声明 `inject = ['tools']`，用 `defineTool` 定义 "
                "name / description / parameters / output.schema / output.render / execute，"
                "通过 `ctx.tools.register(...)` 注册；用 `ctx.on('tools/result', ...)` 观察调用结果。\n"
                "8. 验证交付：给出可直接运行的 cordis.yml 片段、启动命令与预期输出；"
                "先做最小可运行验证，再逐步扩展，出错时优先检查路径拼写与依赖是否齐全。\n"
                "约束：不要臆造 DSH / Cordis 未提供的 API 或服务名，涉及内部能力时先查阅 cordis-surface "
                "与子系统文档；产出使用 TypeScript，注释精简，只修改仓库约定目录内的文件。",
            ),
        ]
        existing_names = {name for (name,) in db.query(Preset.name).all()}
        is_first_preset = not existing_names
        for name, mode, description, prompt in seed_presets:
            if name in existing_names:
                continue
            db.add(
                Preset(
                    name=name,
                    mode=mode,
                    description=description,
                    system_prompt=prompt,
                    is_active=is_first_preset and name == "标准模式",
                )
            )
        db.commit()
    # 平台内置能力插件：把平台自身业务能力以声明式插件注册进插件表（幂等，不覆盖用户修改）
    try:
        from .core.builtin_plugins import (
            audit_preset_plugin_bindings,
            migrate_preset_plugin_ids,
            seed_builtin_plugins,
        )

        with SessionLocal() as db:
            seeded = seed_builtin_plugins(db)
            if seeded["created"]:
                print(f"[startup] 平台内置插件已注册: {seeded['created']}")
            migrated = migrate_preset_plugin_ids(db)
            if migrated["updated"]:
                print(f"[startup] Preset 已补绑内置工具插件: {migrated['updated']}")
            for warning in audit_preset_plugin_bindings(db):
                print(f"[startup] 内置工具插件自检: {warning}")
    except Exception as e:
        print(f"[startup] 平台内置插件注册跳过: {e}")
    # Cordis 市场插件 prompt → Plugin 表（声明式同步，让 local runtime 也能注入 Cordis prompt）
    try:
        from .core.plugin_market import sync_market_prompts_to_plugin_table

        with SessionLocal() as db:
            result = sync_market_prompts_to_plugin_table(db)
            if result.get("added") or result.get("updated"):
                print(f"[startup] Cordis 市场插件 prompt 同步: added={result.get('added')} updated={result.get('updated')} skipped={result.get('skipped')}")
    except Exception as e:
        print(f"[startup] Cordis prompt 同步跳过: {e}")

    # MCP 子应用生命周期（启动内部会话管理器）+ 定时任务调度器
    async with mcp_app.lifespan(app):
        await scheduled_task_scheduler.start()
        # 市场插件 → 平台聊天 profile（weftrix）一次性声明式同步（后台执行，不阻塞启动）
        import asyncio
        import logging

        from .core.plugin_market import sync_platform_profile

        async def _sync_platform_plugins() -> None:
            log = logging.getLogger(__name__)
            try:
                result = await sync_platform_profile()
            except Exception:  # noqa: BLE001 - 同步失败不影响平台启动
                log.warning("市场插件平台同步失败", exc_info=True)
                return
            if result.get("added") or result.get("removed") or result.get("errors"):
                log.info("市场插件平台同步结果: %s", result)

        asyncio.create_task(_sync_platform_plugins())
        try:
            yield
        finally:
            from .core import dsh_web

            await dsh_web.shutdown()
            await scheduled_task_scheduler.stop()


app = FastAPI(title="Weftrix", version="0.1.0", lifespan=lifespan)

# RBAC 权限中间件（先注册，保证 CORS 仍是最外层）
app.middleware("http")(rbac_middleware)
# 审计采集中间件：注册在 RBAC 之后 → 位于其外层，可记录被拒绝的越权请求
app.middleware("http")(audit_middleware)

app.add_middleware(
    CORSMiddleware,
    # 按配置收敛允许的前端源，不用通配：token 支持 ?token= query 传递，
    # allow_origins=["*"] 会让任意站点携带凭据访问后端接口。
    allow_origins=settings.allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.mount(settings.platform_mcp_mount, mcp_app)
app.mount(
    "/api/files",
    StaticFiles(directory=settings.attachments_dir, check_dir=False),
    name="files",
)


@app.get("/api/health")
def health() -> dict:
    from .core.dsh_runtime import DshRuntime

    return {
        "status": "ok",
        "dsh_sdk_available": DshRuntime.sdk_available(),
        "runtime_mode": settings.dsh_runtime_mode,
        "platform_mcp_url": f"{settings.platform_mcp_mount}{settings.platform_mcp_path}",
    }
