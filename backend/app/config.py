"""应用配置：路径、数据库、dsh home 等。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ 目录
BASE_DIR = Path(__file__).resolve().parent.parent
# 项目根目录（aiops开源项目）
PROJECT_ROOT = BASE_DIR.parent

# CORS 默认允许的本地开发源：后端直接监听 127.0.0.1 时前端的常见地址。
# 生产部署请通过 AIOPS_ALLOWED_ORIGINS 显式配置实际前端域名（逗号分隔），
# 不要使用 "*"：token 支持 ?token= query 传递（SSE/EventSource 需要），
# 通配 origin 会让任意站点都能携带凭据访问后端接口。
_DEFAULT_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8080",
    "http://127.0.0.1:8080",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]


class Settings(BaseSettings):
    """全局配置，支持环境变量覆盖（AIOPS_ 前缀）。"""

    model_config = SettingsConfigDict(env_prefix="AIOPS_")

    # 数据目录：SQLite、dsh home 放在项目 data/ 下（运行时内部数据）
    data_dir: Path = PROJECT_ROOT / "data"
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'aiops.db').as_posix()}"

    # dsh home：真实 SDK 运行时的 profile/会话存储目录
    dsh_home: Path = PROJECT_ROOT / "data" / "dsh_home"
    # agent 工作区：默认指向项目根目录（让 Agent 能直接读写当前项目的文件）
    # 会话可单独绑定子目录（Session.workspace_dir 覆盖此默认值）
    workspace: Path = PROJECT_ROOT

    # 运行时模式：local=默认，平台内置本地运行时（无需 dsh）；
    # sdk=真实驱动 deepseek-harness-sdk（工具经 MCP 桥接注册）；auto=有 SDK 则用 SDK
    dsh_runtime_mode: str = "local"
    # dsh SDK 运行时使用的 profile：平台对话生效的市场插件组合（聊天型插件同步于此）
    dsh_profile: str = "weftrix"
    # 可选：显式指定 dsh CLI 的 bin.js 路径（AIOPS_DSH_BIN），
    # 便于使用独立安装目录或避开全局 npm 目录损坏；留空则自动探测全局安装
    dsh_bin: str = ""
    # SDK 模式优先使用 deepseek-harness-runtime 自带的单文件运行时：
    # 版本与 Python SDK 严格匹配、冷启动只需数秒、无需全局 npm 安装；
    # 设为 0/false 可回退到系统 node + 全局 @deepseek-ai/dsh（可用市场插件 profile）
    dsh_use_bundled: bool = True

    # 内置工具插件化装配开关：
    # on=只下发按 Preset 启用的内置工具插件对应的工具（默认，已正式切换）；
    # off=全量内置工具（回滚用）；dual=按插件装配并与全量结果比对日志
    tool_plugin_gate: str = "on"

    # 平台自身地址：MCP 桥接子进程回调内部接口（ask_user 等）时使用
    platform_base_url: str = "http://127.0.0.1:8000"

    # 平台 MCP Server 对外路径（挂载在主应用下）
    platform_mcp_mount: str = "/platform"
    platform_mcp_path: str = "/mcp"

    # DSH 官方 Web GUI 默认端口（dsh web 由平台托管启动，占用时自动顺延）
    dsh_web_gui_port: int = 3080

    # ---- 手机验证码登录 ----
    # 登录页是否展示「手机验证码」入口
    sms_login_enabled: bool = True
    # 通用短信网关 Webhook：POST {"phone", "code", "ttl"}；为空时使用本地调试模式
    sms_webhook: str = ""
    # 未配置短信网关时，是否在获取验证码接口返回 debug_code（仅限内网/演示环境）
    sms_debug_code: bool = True
    # 验证码有效期与重发间隔（秒）
    sms_code_ttl_sec: int = 300
    sms_resend_sec: int = 60

    # ---- 向量库（Weaviate）----
    # 自有知识库的切片向量写入 Weaviate；留空表示禁用向量检索（退回关键词检索）
    weaviate_url: str = ""
    weaviate_grpc: str = ""
    # 服务端开启匿名访问时留空；开启鉴权时填写 API Key
    weaviate_api_key: str = ""
    weaviate_timeout_s: float = 15.0

    # ---- 安全 ----
    # 会话签名密钥：生产环境务必通过 AIOPS_SECRET_KEY 覆盖（部署脚本会自动生成）。
    # 默认留空：不硬编码可预测值，未设置时在模块加载时生成随机密钥并告警（见下方）。
    secret_key: str = ""

    # CORS 允许的前端源列表（逗号分隔，支持 "*" 但不建议）：
    # 默认仅本地开发源；生产部署请通过 AIOPS_ALLOWED_ORIGINS 配置实际前端域名。
    # 不要默认 "*"：token 支持 ?token= query 传递（SSE/EventSource 需要），
    # 通配 origin 会让任意站点携带凭据访问后端接口。
    allowed_origins: list[str] = list(_DEFAULT_ALLOWED_ORIGINS)

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: Any) -> Any:
        """支持逗号分隔的 AIOPS_ALLOWED_ORIGINS，避免要求 JSON 数组写法。"""
        if isinstance(value, str):
            items = [part.strip() for part in value.split(",")]
            return [item for item in items if item]
        return value

    # ---- 定时任务 ----
    # 启用 DB 定时任务调度器：按周期 / 间隔 / 单次自动执行提示词
    scheduled_tasks_enabled: bool = True

    @property
    def attachments_dir(self) -> Path:
        return self.workspace / "attachments"

    @property
    def patches_dir(self) -> Path:
        """dsh patch 文件目录（MCP 配置热加载载体）。"""
        return self.dsh_home / "patches"

    @property
    def kb_files_dir(self) -> Path:
        """自有知识库原文存储目录：上传文档保留原始字节，供按原格式在线预览。"""
        return self.data_dir / "kb_files"

    @property
    def skill_packages_dir(self) -> Path:
        """技能包存储目录：按技能 id 保存原始 zip 与解压后的附件文件。"""
        return self.data_dir / "skill_packages"

    def ensure_dirs(self) -> None:
        for p in (
            self.data_dir,
            self.dsh_home,
            self.workspace,
            self.attachments_dir,
            self.patches_dir,
            self.kb_files_dir,
            self.skill_packages_dir,
        ):
            p.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()

if not settings.secret_key.strip():
    # 安全默认：未设置 AIOPS_SECRET_KEY 时生成一次性随机密钥并告警，
    # 避免使用可预测的硬编码默认值（重启后旧 token 失效，需重新登录）。
    import secrets as _secrets

    settings.secret_key = _secrets.token_hex(32)
    print(
        "[security] WARN: 未设置 AIOPS_SECRET_KEY，已生成一次性随机会话签名密钥。"
        "重启后所有会话令牌将失效，生产环境请在环境变量中显式配置。",
        flush=True,
    )
