"""dsh 运行时适配层。

职责：对上（API 层）暴露与官方 deepseek-harness Python SDK 一致的接口
（DeepSeekHarness / RunResult / session.run / on_notification 语义）；
对下根据运行环境选择后端：

- 若环境变量 AIOPS_DSH_RUNTIME_MODE=sdk 或 auto 且已安装 deepseek-harness-sdk，
  则驱动真实 dsh CLI 子进程；
- 否则使用内置 LocalHarnessRuntime（本地运行时），保证平台开箱可运行、可测试。

本地运行时严格模拟 SDK 的 RunResult / notifications 结构，
MCP patch 文件格式遵循官方 @deepseek-ai/dsh-mcp-client schema，
因此切换真实 SDK 无需改动任何上层代码。
"""
from __future__ import annotations

import asyncio
import atexit
import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from ..config import settings
from . import dsh_capabilities
from .mcp_bridge import (
    BRIDGE_SERVER_NAME,
    bridge_enabled,
    bridge_patch,
    bridge_signature,
    write_manifest,
)
from .plugins import strip_plugin_prompt
from .runtime_mode import get_runtime_mode

# 轨迹事件回调：(event_type, payload) -> None（在异步上下文中被调用）
EventCallback = Callable[[str, dict[str, Any]], None]

logger = logging.getLogger(__name__)

ContentBlock = dict[str, Any]


@dataclass
class ModelParams:
    """模型参数：与 dsh SDK 初始化参数一一对应。"""

    provider: str = "deepseek-official"
    model: str = "deepseek-v4-flash"
    base_url: str | None = None
    api_key: str | None = None
    reasoning_effort: str | None = None
    max_tokens: int | None = None


@dataclass
class RunResult:
    """与官方 SDK RunResult 对齐：final_response / finish_reason / events / notifications。"""

    session_id: str
    final_response: str = ""
    reasoning: str = ""  # 推理过程（Qwen3 等 thinking 模型的 reasoning_content）
    finish_reason: str | None = None  # completed | max-tokens | error
    # 多模态输出：图片生成模型（qwen-image-* 等）可能返回图片内容块
    final_images: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)  # 根会话事件
    notifications: list[dict[str, Any]] = field(default_factory=list)  # 会话树通知


@dataclass
class RuntimeContext:
    """一次运行所需上下文：模型参数 + preset 系统提示词 + MCP patch + DB 会话工厂。

    session_factory 由 RunManager 在启动时注入，供本地运行时在后台任务中
    开启独立 DB 会话调用 MCP 工具（请求级会话此时已关闭）。
    """

    model_params: ModelParams
    system_prompt: str = ""
    patches: tuple[str, ...] = ()  # dsh patch 文件绝对路径（MCP 配置热加载）
    # 当前 Preset 允许的 MCP 服务器名（工具白名单）；空元组表示该 Preset 不启用任何 MCP
    mcp_server_names: tuple[str, ...] = ()
    # 当前 Preset 启用的插件：指令扩展 + 声明式工具（OpenAI tools 规格，已带 plugin__ 前缀）
    plugin_prompt: str = ""
    plugin_tools: tuple[dict[str, Any], ...] = ()
    # 内置工具装配结果：None 表示沿用全量内置工具（AIOPS_TOOL_PLUGIN_GATE=off/dual），
    # 非 None 时运行时只下发按 Preset 启用的内置工具插件对应的工具（=on）
    builtin_tool_specs: tuple[dict[str, Any], ...] | None = None
    # 思考模式：关闭时不向模型下发 enable_thinking，也不展示本地推理步骤
    thinking: bool = True
    # 用户取消信号（前端「停止生成」按钮触发）；运行时在流式 chunk 间检查
    cancel_event: asyncio.Event | None = None
    # Auto 调度标记：run/start 事件里会回传给前端「实际选了哪个模型 / 为什么」
    auto_routed: bool = False
    auto_model_name: str | None = None
    auto_choice: str | None = None  # "visual" | "strong" | "fast" | "default"
    auto_reason: str | None = None  # 人类可读的调度原因
    # 本轮注入的长期记忆条数（0 表示未注入；前端/轨迹可用于核对记忆是否生效）
    memory_injected: int = 0
    # 本轮实际注入的记忆条目（id/content/category/source），供前端记忆抽屉白盒展示
    memory_items: tuple[dict[str, str], ...] = ()
    # 本轮检索调试信息（召回、评分、Token 消耗、未注入原因），供 Memory Center 展示
    memory_debug: dict[str, Any] = field(default_factory=dict)
    # 当前 Preset（Agent）id 与团队上下文，用于后端记忆作用域过滤
    agent_id: str | None = None
    team_id: str | None = None
    # 当前会话所属用户：平台内置工具据此做数据隔离
    user_id: str = ""
    # 当前运行使用的模型配置 id，供异步记忆提取复用
    model_config_id: str = ""
    # 权限预设：readonly(只读) / workspace(工作区内修改) / full(完全访问)
    access_mode: str = "workspace"
    # 助手模式：chat(纯对话,不调用任何工具) / agent(可规划并调用工具)
    mode: str = "agent"
    # 用户已确认继续用 Chat：本轮跳过「写任务识别」，避免重复提示
    skip_mode_guard: bool = False
    # 本轮是否启用联网搜索：开启后运行前先检索并注入实时结果（Chat 模式同样可用）
    web_search: bool = False
    # DeepSeek Search API 凭据：内置搜索在非 DeepSeek 模型路由下需要它，
    # 缺失时不得声称「内置搜索可用」，否则 dsh 会隐藏 web_search 工具
    deepseek_search_key: str = ""
    # 会话绑定的工作区目录（相对 settings.workspace）；None 表示默认会话目录
    workspace_dir: str | None = None
    # Preset 绑定的知识库（数据集）；None 表示未绑定，kb_search 将拒绝检索
    kb_dataset_id: str | None = None
    kb_dataset_name: str | None = None
    # 对外智能体调用标识与凭证：桥接子进程据此生成可匿名访问的产物下载链接
    public_agent_id: str | None = None
    public_agent_token: str = ""
    # 是否输出来源引用：关闭时模型不被要求标注来源，且 kb_search 结果不落库 kb_sources
    citation_enabled: bool = True
    session_factory: Any = None
    # 会话历史（仅本地运行时拼进 messages；SDK 由 harness 自身延续会话）
    history: list[dict[str, str]] = field(default_factory=list)
    # 历史任务产物提示词：引导模型复用已有查询结果，避免重复调用 MCP
    artifact_prompt: str = ""
    # 本轮是否允许复用历史工具结果（用户要求最新/重新执行时为 False）
    reuse_tool_results: bool = True
    # 结构化任务上下文提示词：SDK / 本地运行时每轮注入，新任务时为空
    task_prompt: str = ""
    # 本轮请求与上一轮任务的关系：continue / modify / supplement / correct / new_task
    followup_intent: str = "unknown"
    # 本轮是否需要先向用户澄清（如「从节点开始」存在歧义）
    needs_clarify: bool = False
    # 白盒信息：本轮注入了多少条任务步骤 / 可复用产物，供轨迹与测试核对
    task_step_count: int = 0
    artifact_count: int = 0


class SdkStartupError(RuntimeError):
    """SDK 子进程启动或首轮通信失败，且尚未产出任何内容（可安全回退本地运行时）。"""


class DshRuntime:
    """运行时门面：屏蔽真实 SDK 与本地运行时差异。"""

    def __init__(self, context: RuntimeContext):
        self.context = context
        self.mode: Literal["sdk", "local"] = self._select_mode()
        if self.mode == "sdk":
            self._impl: Any = _SdkHarness(context)
        else:
            from .local_runtime import LocalHarnessRuntime

            self._impl = LocalHarnessRuntime(context)

    @staticmethod
    def sdk_available() -> bool:
        return dsh_capabilities.sdk_available()

    def _select_mode(self) -> Literal["sdk", "local"]:
        # Chat 模式强制走本地运行时：dsh profile 自带 shell / 文件写入等内置工具，
        # 仅靠提示词约束无法保证「只读对话」，本地运行时 Chat 分支不下发任何工具，
        # 也不会启动工具桥，从机制上保证 Chat 不会写文件或执行命令。
        if (self.context.mode or "agent") == "chat":
            return "local"
        # 图片生成模型强制走本地运行时：SDK 通道目前只支持文本输出，
        # 本地运行时已具备 multimodal 解析（_parse_multimodal_content + 非流式降级）
        if "image" in (self.context.model_params.model or "").lower() or "vision" in (
            self.context.model_params.model or ""
        ).lower():
            return "local"
        mode = get_runtime_mode()
        if mode == "local":
            return "local"
        if not self.sdk_available():
            if mode == "sdk":
                raise RuntimeError("运行时设置为 SDK，但未安装 deepseek-harness-sdk")
            return "local"
        # SDK 已安装：后端优先用 SDK 自带的单文件运行时，其次系统 node + 全局 dsh CLI；
        # auto 模式下两者都缺失则回退本地运行时
        if _sdk_backend_ready():
            return "sdk"
        if mode == "sdk":
            raise RuntimeError(
                "运行时设置为 SDK，但未找到可用的 dsh 后端："
                "deepseek-harness-runtime 自带运行时不可用，"
                "且系统缺少 Node.js / 全局 @deepseek-ai/dsh。"
                "请重新安装 deepseek-harness-sdk，或执行 npm i -g @deepseek-ai/dsh 后重启平台"
            )
        return "local"

    async def run(
        self,
        session_id: str,
        blocks: list[ContentBlock],
        on_event: EventCallback | None = None,
    ) -> RunResult:
        """执行一轮对话。blocks 为 dsh 内容块数组（text/image），on_event 接收轨迹事件。"""
        global _sdk_cooldown_until
        # 冷却期内不再重复尝试 SDK 冷启动，直接本地运行时兜底（附提示）。
        if self.mode == "sdk" and time.monotonic() < _sdk_cooldown_until:
            return await self._run_local(session_id, blocks, on_event, notice=True)
        try:
            return await self._impl.run(session_id, blocks, on_event)
        except SdkStartupError as exc:
            _sdk_cooldown_until = time.monotonic() + _SDK_FAILURE_COOLDOWN_SECONDS
            logger.warning(
                "SDK 运行时启动失败，本轮回退本地运行时（%ss 内不再尝试 SDK）：%s",
                _SDK_FAILURE_COOLDOWN_SECONDS,
                exc,
            )
            return await self._run_local(session_id, blocks, on_event, notice=True)

    async def _run_local(
        self,
        session_id: str,
        blocks: list[ContentBlock],
        on_event: EventCallback | None,
        *,
        notice: bool,
    ) -> RunResult:
        """切到本地运行时执行本轮，可选在回复前追加回退提示。"""
        from .local_runtime import LocalHarnessRuntime

        self.mode = "local"
        self._impl = LocalHarnessRuntime(self.context)
        result = await self._impl.run(session_id, blocks, on_event)
        if notice:
            result.final_response = f"{_SDK_FALLBACK_NOTICE}{result.final_response}".strip()
        return result

    async def close(self) -> None:
        close = getattr(self._impl, "close", None)
        if close is not None:
            await close()


# ---------------------------------------------------------------- 真实 SDK 运行时（会话进程池）
# runtime 0.2.1 无 session/resume：每个（会话 × 配置指纹）保活一个 harness 子进程，
# 多轮消息复用以延续对话上下文；配置变化 / 空闲超时 / 超容量时自动回收。
_SDK_POOL_MAX = 8
_SDK_POOL_IDLE_SECONDS = 20 * 60
_SDK_ACQUIRE_TIMEOUT = 600.0
# dsh 安装目录约 9.5 万个文件；在带文件过滤驱动（如 360 安全卫士）的
# Windows 上，ESM 解析与模块加载的每次 stat/realpath 都经过扫描，
# 冷启动实测可达 3.5-4 分钟。90 秒会误报 "Initialize timed out"。
# 可用 AIOPS_DSH_INIT_TIMEOUT 覆盖（秒），便于在慢盘/快盘环境调参。
def _env_seconds(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name) or default)
    except ValueError:
        return default
    return value if value > 0 else default


_SDK_INIT_TIMEOUT = _env_seconds("AIOPS_DSH_INIT_TIMEOUT", 480.0)
# 单轮（prompt）请求超时：SDK 默认无限等待，遇到运行时不响应会永久挂起；
# 这里给一个上限，超时后按启动失败回退本地运行时，避免用户一直等。
_SDK_REQUEST_TIMEOUT = _env_seconds("AIOPS_DSH_REQUEST_TIMEOUT", 600.0)
# 初始化完成后等待首个会话事件的上限：正常运行时几秒内就会输出事件，
# 长时间没有任何事件说明运行内部卡住（如等待缺失服务），应尽快失败并回退。
_SDK_FIRST_EVENT_TIMEOUT = _env_seconds("AIOPS_DSH_FIRST_EVENT_TIMEOUT", 90.0)
# SDK 子进程启动失败后的冷却窗口：期间直接用本地运行时，
# 避免用户每发一条消息都要再等一次冷启动超时。
_SDK_FAILURE_COOLDOWN_SECONDS = 10 * 60
_sdk_cooldown_until = 0.0
_SDK_FALLBACK_NOTICE = (
    "（SDK 运行时未能启动，已自动改用本地运行时完成本轮回答。"
    "可稍后在「运行时设置」重新切换到 SDK 重试；若持续失败，请把项目目录与 dsh 安装目录"
    "加入安全软件信任列表。）\n\n"
)
# 自定义端点的默认输出预算：DSH 未声明容量时按 128000 兜底，
# 会挤压输入上下文；这里用常规值，用户可在模型配置里显式覆盖。
_DEFAULT_MAX_OUTPUT_TOKENS = 8192

# 权限预设 → dsh 沙箱模式：dsh-base 读取 DSH_PERMISSION_MODE 决定 sandbox-policy
# 默认模式与审批策略。SDK 运行时自带 read / write / edit / pwsh 等原生工具，
# 仅靠桥接工具名拦截无法阻止写文件，必须由 dsh 文件沙箱在机制层执行。
_DSH_PERMISSION_MODES = {
    "readonly": "read-only",
    "workspace": "workspace-write",
    "full": "danger-full-access",
}


def dsh_permission_mode(access_mode: str | None) -> str:
    """把平台权限预设映射为 dsh 沙箱模式，未知值按工作区内修改处理。"""
    return _DSH_PERMISSION_MODES.get((access_mode or "workspace").lower(), "workspace-write")


def reset_sdk_cooldown() -> None:
    """清除 SDK 启动失败冷却（用户重新选择 SDK 运行时时调用，允许再次尝试）。"""
    global _sdk_cooldown_until
    _sdk_cooldown_until = 0.0


def _sdk_startup_failure(exc: BaseException) -> bool:
    """判断异常是否为「子进程没起来 / 运行时无响应」这类可回退的启动失败。

    模型调用失败会以 ``finish_reason=error`` 返回而不是抛异常；只有 SDK 的
    JSON-RPC 请求超时（初始化 / prompt）与通道关闭才算启动失败，
    且调用方会额外确认本轮尚无任何事件产出，避免重复回答。
    """
    if isinstance(exc, TimeoutError):
        return "timed out waiting for DeepSeek Harness runtime" in str(exc)
    return type(exc).__name__ == "TransportClosedError"


def _harness_diagnostics(entry: Any) -> str:
    """取 SDK 子进程 stderr 尾部，用于定位「初始化完成但没有任何响应」。

    AIOPS_DSH_DEBUG_DIAG=1 时额外落盘到 %TEMP%/dsh_stall_diag.txt。
    """
    try:
        client = getattr(getattr(entry, "harness", None), "client", None)
        text = (client._runtime_diagnostics() if client is not None else "") or ""
    except Exception:  # noqa: BLE001 - 诊断信息获取失败不影响主流程
        return ""
    text = text.strip()
    if text and os.environ.get("AIOPS_DSH_DEBUG_DIAG") == "1":
        try:
            (Path(os.environ.get("TEMP", ".")) / "dsh_stall_diag.txt").write_text(
                text, encoding="utf-8"
            )
        except OSError:
            pass
    return text



def _locate_dsh_launch() -> tuple[str, str]:
    """定位系统 node 与全局 dsh bin.js（统一走版本适配层，升级后自动失效缓存）。"""
    return dsh_capabilities.sdk_launch()


# dsh 原生 DeepSeek 模型路由：web 搜索按路由选择提供方（服务端搜索 vs Search API）
_DEEPSEEK_MODEL_ROUTES = {"deepseek-official", "deepseek-account"}


def _sdk_backend_ready() -> bool:
    """SDK 后端是否就绪：自带单文件运行时优先，其次系统 node + 全局 dsh CLI。"""
    if bool(getattr(settings, "dsh_use_bundled", True)) and _bundled_runtime_available():
        return True
    try:
        _locate_dsh_launch()
    except RuntimeError:
        return False
    return True


def sdk_runtime_usable() -> bool:
    """当前配置下 SDK 运行时是否可用（local 模式 / 缺后端 / 缺 SDK 均不可用）。"""
    if get_runtime_mode() == "local":
        return False
    if not dsh_capabilities.sdk_available():
        return False
    return _sdk_backend_ready()


def builtin_web_search_usable() -> bool:
    """内置联网搜索是否可用：SDK 运行时可用且 dsh 版本支持按模型路由选提供方。"""
    return sdk_runtime_usable() and dsh_capabilities.builtin_web_search_available()


def deepseek_search_key(context: RuntimeContext) -> str:
    """本轮可用的 DeepSeek Search 凭据（优先上下文，其次启动环境）。"""
    key = (getattr(context, "deepseek_search_key", "") or "").strip()
    return key or (os.environ.get("DEEPSEEK_API_KEY") or "").strip()


def web_search_credentials_ready(context: RuntimeContext) -> bool:
    """当前模型路由是否具备内置搜索凭据。

    DeepSeek 模型路由用会话自身的 API Key（dsh 会导出为 DEEPSEEK_API_KEY）；
    其他路由走 DeepSeek Search API，必须显式拿到 DeepSeek Key。缺凭据时 dsh
    会静默撤下 web_search 工具，所以平台必须先判断，避免报「工具未注册」。
    """
    mp = context.model_params
    if sdk_provider_name(mp) in _DEEPSEEK_MODEL_ROUTES:
        return bool((mp.api_key or "").strip() or (os.environ.get("DEEPSEEK_API_KEY") or "").strip())
    return bool(deepseek_search_key(context))


def builtin_web_search_ready(context: RuntimeContext) -> bool:
    """内置联网搜索在本轮是否真正可用（版本能力 + 搜索凭据）。"""
    return builtin_web_search_usable() and web_search_credentials_ready(context)


def builtin_web_in_use(context: RuntimeContext) -> bool:
    """本轮是否由 dsh 内置 web 工具承担联网搜索（无需平台预检索）。"""
    return (
        bool(context.web_search)
        and (context.mode or "agent") != "chat"
        and builtin_web_search_ready(context)
    )


def sdk_provider_name(mp: ModelParams) -> str:
    """平台模型 provider → dsh SDK provider。

    DeepSeek 官方路由保持原值（即使填了 base_url + api_key），这样 dsh-web 才能
    按模型路由选中服务端搜索；其余 OpenAI 兼容端点统一映射为 custom。
    """
    if mp.provider in _DEEPSEEK_MODEL_ROUTES:
        return mp.provider
    if mp.provider == "custom" or (mp.base_url and mp.api_key):
        return "custom"
    return mp.provider


def web_search_provider_name(mp: ModelParams) -> str:
    """联网搜索提供方：DeepSeek 路由用服务端搜索，其他模型用 DeepSeek Search API。"""
    if sdk_provider_name(mp) in _DEEPSEEK_MODEL_ROUTES:
        return "deepseek-official"
    return "deepseek-search-api"


# 平台插件 dsh-web-search 的工具命名前缀（与 dsh 内置 web 工具重复）
PLATFORM_WEB_PLUGIN_PREFIX = "plugin__dsh-web-search__"


def strip_platform_web_plugin_tools(context: RuntimeContext) -> None:
    """按本轮联网搜索开关决定平台 web 插件工具的去留。

    只有「本轮开启联网搜索」且平台插件通道确实承担搜索（内置未接管）时，
    才保留 plugin__dsh-web-search__* 工具与对应插件指令；其余情况一律撤下，
    否则开关关闭时模型仍能调用平台插件上网，表现为「没开联网搜索也能搜」。
    """
    if context.web_search and not builtin_web_in_use(context):
        return
    context.plugin_tools = tuple(
        spec
        for spec in context.plugin_tools
        if not str(((spec or {}).get("function") or {}).get("name", "")).startswith(
            PLATFORM_WEB_PLUGIN_PREFIX
        )
    )
    context.plugin_prompt = strip_plugin_prompt(context.plugin_prompt, "dsh-web-search")


# 联网搜索关闭时的终端外网守卫（Cordis 插件，机制层 deny，不依赖提示词）
_WEB_GUARD_PLUGIN = Path(__file__).resolve().parent / "dsh_plugins" / "web_guard.mjs"


def _web_guard_patch() -> str:
    """生成 web 守卫插件 patch：插件自身按环境变量决定是否拦截。"""
    body = (
        "- insert:\n"
        "    - id: aiops-web-guard\n"
        f"      name: {_WEB_GUARD_PLUGIN.as_uri()}\n"
    )
    return _write_patch("web-guard", body, stable=True)


def _write_patch(kind: str, body: str, *, stable: bool = False) -> str:
    """把 patch 内容按 sha1 命名落盘（内容不变则复用；原子替换避免并发读半写文件）。"""
    digest = hashlib.sha1(body.encode("utf-8")).hexdigest()[:8]
    name = f"sdk-{kind}.yml" if stable else f"sdk-{kind}-{digest}.yml"
    path = settings.patches_dir / name
    try:
        if path.is_file() and path.read_text(encoding="utf-8") == body:
            return str(path)
    except OSError:
        pass
    settings.patches_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(path)
    return str(path)


def _yaml_block(text: str) -> str:
    """多行文本转 YAML block scalar（|- 保持换行，6 空格缩进）。"""
    lines = text.strip("\n").splitlines() or [""]
    return "|-\n" + "\n".join("      " + line for line in lines)


def _sdk_patches(context: RuntimeContext, session_id: str) -> tuple[tuple[str, ...], dict[str, str]]:
    """构建 SDK 模式 patch 列表与需注入子进程的环境变量。"""
    patches: list[str] = []
    env: dict[str, str] = {}
    mp = context.model_params

    # 生产运行时不需要 HMR / 插件市场等开发面板：关闭后冷启动少加载一批模块。
    patches.append(
        _write_patch(
            "lean",
            "- id: hmr\n  disabled: true\n"
            "- id: plugin-manager\n  disabled: true\n"
            "- id: tool-plugin-manager\n  disabled: true\n",
            stable=True,
        )
    )

    # 1. 自定义 provider：只有非 DeepSeek 路由的 base_url + api_key 才按 custom 处理
    #    （dashscope compatible-mode / volces ark / 自建 vLLM 等全是 OpenAI 兼容端点）
    if sdk_provider_name(mp) == "custom" and mp.base_url:
        # DSH 对未声明容量的模型按「上下文 262144 / 单次输出 128000」兜底，
        # 会把可用输入压到 134144 token；长上下文会话很容易在这里被端点拒绝。
        # 未显式配置 max_tokens 时给一个常规输出预算，留足输入空间，
        # 同时让 DSH 的自动压缩早于硬上限触发。
        output_budget = mp.max_tokens or _DEFAULT_MAX_OUTPUT_TOKENS
        body = (
            "- id: llm-pi-ai\n"
            "  config:\n"
            "    providers:\n"
            "      custom:\n"
            "        displayName: Custom OpenAI\n"
            "        api: openai-completions\n"
            f"        baseURL: {mp.base_url}\n"
            "        apiKeyEnv: AIOPS_CUSTOM_API_KEY\n"
            "        models:\n"
            f"          - id: {mp.model}\n"
            f"            maxTokens: {output_budget}\n"
        )
        patches.append(_write_patch("provider-custom", body))
        env["AIOPS_CUSTOM_API_KEY"] = mp.api_key or ""

    # 2. 系统提示词（preset + 插件指令）：覆盖 sdk-app 默认 personaPrefix
    #    Chat 模式不注入插件指令（插件可能带工具用法），只追加纯对话约束
    chat_mode = (context.mode or "agent") == "chat"
    prompt = context.system_prompt
    if context.plugin_prompt and not chat_mode:
        prompt = f"{prompt}\n\n{context.plugin_prompt}" if prompt else context.plugin_prompt
    if chat_mode:
        from .chat_mode_guard import CHAT_MODE_RULES

        prompt = f"{prompt.rstrip()}{CHAT_MODE_RULES}" if prompt.strip() else CHAT_MODE_RULES.strip()
    if prompt.strip():
        body = "- id: system-prompt\n  config:\n    personaPrefix: " + _yaml_block(prompt) + "\n"
        patches.append(_write_patch("system-prompt", body))

    # 3. webServer 服务：聊天型市场插件（feiyu 系 / inner-browser-use）硬依赖，
    #    仅监听本地回环、端口 0 由系统分配，不与官方 GUI 冲突
    webserver = (
        "- insert:\n"
        "    - id: webserver\n"
        "      name: '@deepseek-ai/dsh-host-webserver'\n"
        "      config:\n"
        "        host: 127.0.0.1\n"
        "        port: 0\n"
    )
    patches.append(_write_patch("webserver", webserver, stable=True))

    # 4. 平台内置工具（fs / office / ssh / shell）+ 插件工具 + ask_user：
    #    以 stdio MCP Server 形式注册进 dsh profile（SDK 只认 MCP / Cordis 插件）
    if bridge_enabled(context):
        entry = bridge_patch(context, session_id)
        patches.append(
            _write_patch(
                "platform-tools", yaml.safe_dump([entry], allow_unicode=True, sort_keys=False)
            )
        )

    # 5. Preset 允许的 MCP 服务器 patch（Chat 模式不接入任何外部工具）
    if not chat_mode:
        patches.extend(context.patches)

    # 6. 联网搜索：输入框开关直接控制 dsh 内置 web 工具（web_search / web_fetch）。
    #    - web_fetch 走匿名 HTTP 抓取，开关开启即可用，不依赖搜索凭据；
    #    - web_search 按模型路由固定提供方：
    #      DeepSeek 路由 → deepseek-official（服务端搜索，免费）
    #      其他模型路由 → deepseek-search-api（需显式给出 DeepSeek 端点与凭据，
    #      否则 dsh 会拿当前模型如自建 vLLM 的 base URL 拼 /v1/tools/search，必然 404）。
    web_on = not chat_mode and bool(getattr(context, "web_search", False))
    search_on = web_on and builtin_web_search_ready(context)
    tool_web_body = (
        "- id: tool-web\n"
        "  config:\n"
        f"    search: {'true' if search_on else 'false'}\n"
        f"    fetch: {'true' if web_on else 'false'}\n"
        "    searchTimeoutMs: 60000\n"
    )
    patches.append(_write_patch("tool-web", tool_web_body))
    if web_on:
        search_provider = web_search_provider_name(mp)
        web_lines = ["- id: web", "  config:"]
        if search_on:
            web_lines.append(f"    searchProvider: {search_provider}")
        web_lines.append("    fetchProvider: http")
        patches.append(_write_patch("web", "\n".join(web_lines) + "\n"))
        if search_on and search_provider == "deepseek-search-api":
            key = deepseek_search_key(context)
            if key:
                env["AIOPS_DEEPSEEK_SEARCH_KEY"] = key
            patches.append(
                _write_patch(
                    "web-deepseek-api",
                    "- id: web-deepseek-api\n"
                    "  config:\n"
                    "    searchBaseURL: https://api.deepseek.com/v1/tools\n"
                    "    searchApiKeyEnv: AIOPS_DEEPSEEK_SEARCH_KEY\n",
                )
            )

    # 7. 联网搜索开关同时也是终端出网权限：关闭时挂 web 守卫插件，
    #    在 tools/pre-execute 拒绝 bash / pwsh / shell__exec 的外网访问，
    #    避免模型绕过开关用 curl 自行搜索网页。
    if not chat_mode:
        patches.append(_web_guard_patch())
    env["AIOPS_WEB_SEARCH_OFF"] = "0" if web_on else "1"

    # 8. 权限预设 → dsh 沙箱模式：只读必须由 dsh 文件沙箱拒绝原生写操作，
    #    否则模型可以绕过桥接工具名拦截，直接用 read/write/edit 改文件
    permission_mode = dsh_permission_mode(context.access_mode)
    env["DSH_PERMISSION_MODE"] = permission_mode

    # 9. Windows 自带单文件运行时起不了 ACL 沙箱（沙箱用 process.execPath 拉起
    #    runner.js，单文件 exe 会被 CLI 当成 profile 名解析 → invalid profile name），
    #    受限模式下原生 pwsh/bash 必然失败，直接不下发这两个工具，让模型改用
    #    平台 shell__exec（同样受权限预设约束）；完全访问不走沙箱，保留原生 shell。
    if _windows_native_shell_unavailable(permission_mode):
        patches.append(_write_patch("windows-native-shell-off", _native_shell_off_patch()))
    return tuple(patches), env


def _windows_native_shell_unavailable(permission_mode: str) -> bool:
    """Windows + 自带单文件运行时 + 受限模式：原生 shell 的 ACL 沙箱不可用。"""
    return (
        os.name == "nt"
        and permission_mode != "danger-full-access"
        and bool(getattr(settings, "dsh_use_bundled", True))
        and _bundled_runtime_available()
    )


def _native_shell_off_patch() -> str:
    """关闭原生 pwsh / bash 工具行（保留 shell 服务，避免影响后台任务插件）。"""
    return (
        "- id: tool-pwsh\n"
        "  disabled: true\n"
        "- id: tool-bash\n"
        "  disabled: true\n"
    )


def _platform_tool_name(name: str) -> str:
    """还原平台工具名：mcp__aiops-platform-tools__shell__exec → shell__exec。"""
    prefix = f"mcp__{BRIDGE_SERVER_NAME}__"
    return name[len(prefix):] if name.startswith(prefix) else name


def _sdk_fingerprint(context: RuntimeContext, session_id: str) -> str:
    """进程池指纹：会话 + 模型配置 + 提示词 + patch 内容版本 + 工作区。api_key 只参与哈希。"""
    mp = context.model_params
    h = hashlib.sha1()
    for part in (
        session_id,
        mp.provider,
        mp.model,
        mp.base_url or "",
        mp.reasoning_effort or "",
        str(mp.max_tokens or ""),
        context.system_prompt,
        context.plugin_prompt if (context.mode or "agent") != "chat" else "",
        context.mode,
        # 权限预设映射为子进程环境变量，模式变化必须重建 harness 才能生效
        context.access_mode or "",
        # 联网搜索开关直接改变 tool-web / web patch，切换后必须重建 harness
        "web:1" if getattr(context, "web_search", False) else "web:0",
        # Search 凭据只以哈希参与：换 Key 后必须重建子进程环境变量
        "dsk:" + hashlib.sha1(deepseek_search_key(context).encode("utf-8")).hexdigest()[:8],
        # CLI 升级会改变内置 web 能力与 patch 语义，版本变化时同样重建；
        # 自带运行时版本随 Python 包固定，且未安装 CLI 时探测 PATH 要 0.6s+，跳过
        "" if _bundled_runtime_available() else (dsh_capabilities.cli_version() or ""),
        context.workspace_dir or "",
        mp.api_key or "",
        # 工具集（含插件工具）变化时必须重建 harness：MCP 工具只在进程启动时注册
        bridge_signature(context) if bridge_enabled(context) else "chat",
    ):
        h.update(part.encode("utf-8", "replace"))
        h.update(b"\0")
    for patch in sorted(context.patches):
        try:
            mtime = Path(patch).stat().st_mtime
        except OSError:
            mtime = -1.0
        h.update(f"{patch}:{mtime}".encode())
        h.update(b"\0")
    return h.hexdigest()


class _HarnessEntry:
    """池化条目：一个保活的 harness 子进程及其占用状态。"""

    __slots__ = (
        "harness",
        "fingerprint",
        "dsh_session_id",
        "history_seeded",
        "last_used",
        "busy",
        "released",
    )

    def __init__(self, harness: Any, fingerprint: str, dsh_session_id: str):
        self.harness = harness
        self.fingerprint = fingerprint
        # dsh 会话 id 必须与平台会话 id 解耦：SDK 协议只有 session/prompt，
        # 无法 resume 已持久化会话，重建进程时沿用原 id 会报 already exists。
        self.dsh_session_id = dsh_session_id
        self.history_seeded = False
        self.last_used = time.monotonic()
        self.busy = False
        self.released = threading.Event()


_pool: dict[str, _HarnessEntry] = {}
_pool_lock = threading.Lock()
# 平台会话最近一次使用的「人设指纹」（系统提示词 + 插件指令）。
# 切换 Preset 后 harness 会重建，此时若继续灌入旧历史，模型会沿用旧人设，
# 表现为「切换预设没效果」，因此人设变化时不再补历史。
_persona_seen: dict[str, str] = {}
_persona_lock = threading.Lock()


def _persona_key(context: RuntimeContext) -> str:
    h = hashlib.sha1()
    h.update((context.system_prompt or "").encode())
    h.update(b"\0")
    chat_mode = (context.mode or "agent") == "chat"
    h.update(((context.plugin_prompt or "") if not chat_mode else "").encode())
    h.update(b"\0")
    h.update((context.mode or "agent").encode())
    return h.hexdigest()


def _close_entry(entry: _HarnessEntry) -> None:
    try:
        entry.harness.close()
    except Exception:  # noqa: BLE001 - 回收失败不影响后续
        pass


def _entry_alive(entry: _HarnessEntry) -> bool:
    """子进程未启动（尚未 start）或仍在运行均视为存活。"""
    proc = getattr(getattr(entry.harness, "_client", None), "_proc", None)
    return proc is None or proc.poll() is None


def _sweep_pool() -> None:
    now = time.monotonic()
    for key, entry in list(_pool.items()):
        if not entry.busy and now - entry.last_used > _SDK_POOL_IDLE_SECONDS:
            _close_entry(entry)
            _pool.pop(key, None)


def _evict_if_needed() -> None:
    while len(_pool) >= _SDK_POOL_MAX:
        victim = min(
            (e for e in _pool.values() if not e.busy), key=lambda e: e.last_used, default=None
        )
        if victim is None:
            raise RuntimeError(f"SDK 进程池已满（{_SDK_POOL_MAX} 个会话并发上限），请稍后重试")
        _close_entry(victim)
        _pool.pop(victim.fingerprint, None)


_HISTORY_MESSAGES = 10
_HISTORY_CHARS = 4000


def _history_note(session_id: str) -> str | None:
    """读取平台侧最近消息，为重建后的 dsh 会话补一段上下文。

    SDK 协议没有 session/resume，新 harness 进程只能开新 dsh 会话；
    平台自己存了完整消息，因此这里拼一段节选，避免跨进程重启后完全失忆。
    """
    try:
        from ..database import SessionLocal
        from ..models import Message

        with SessionLocal() as db:
            rows = (
                db.query(Message)
                .filter(Message.session_id == session_id)
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(_HISTORY_MESSAGES + 1)
                .all()
            )
    except Exception:  # noqa: BLE001 - 历史注入失败不影响本轮对话
        return None

    # 最新一条是本次刚写入的用户消息，已经由 blocks 携带，避免重复
    if rows and rows[0].role == "user":
        rows = rows[1:]

    lines: list[str] = []
    for message in reversed(rows):
        text = " ".join(
            str(block.get("text") or "")
            for block in (message.content_blocks or [])
            if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
        if text:
            lines.append(f"[{message.role}] {text[:400]}")
    if not lines:
        return None

    body = "\n".join(lines)
    if len(body) > _HISTORY_CHARS:
        body = body[-_HISTORY_CHARS:]
    return (
        "以下为此前对话（平台侧历史，运行时重启后自动恢复），"
        "请据此延续上下文，不要重复已完成的步骤：\n" + body
    )


def _bundled_native_root() -> Path | None:
    """单文件运行时解析原生模块（koffi 等）的目录。

    该运行时用 pkg 打包，原生 .node 资源按 ``/snapshot/node/node_modules``
    虚拟路径解析；Windows 上 ``path.resolve`` 会补上当前盘符，因此实际查找
    ``<工作区盘符>:\\snapshot\\node\\node_modules``。目录不存在时每一轮都会
    报 "The specified module could not be found ... koffi.node"，不能算可用。
    """
    anchor = Path(settings.workspace).anchor
    return Path(anchor) / "snapshot" / "node" / "node_modules" if anchor else None


_bundled_ready: bool | None = None


def _bundled_runtime_available() -> bool:
    """Python SDK 是否自带可用的单文件 dsh 运行时（无需系统 node / 全局安装）。

    结果按进程缓存：每次探测要读运行时的资源清单（约 40ms），
    而它在运行期不会变化，装/卸运行时后重启生效。
    """
    global _bundled_ready
    if _bundled_ready is not None:
        return _bundled_ready
    try:
        from deepseek_harness_runtime import resolve_bundled_launch_args  # type: ignore

        resolve_bundled_launch_args()
    except Exception:  # noqa: BLE001 - 包缺失/平台不支持/资源不全时回退系统 CLI
        _bundled_ready = False
        return False
    if os.name == "nt":
        root = _bundled_native_root()
        if root is None or not root.is_dir():
            logger.warning(
                "SDK 自带的单文件运行时缺少原生模块目录 %s，改用系统 dsh CLI", root
            )
            _bundled_ready = False
            return False
    _bundled_ready = True
    return True


def _build_harness(context: RuntimeContext, session_id: str) -> Any:
    from deepseek_harness import DeepSeekHarness, DeepSeekHarnessConfig  # type: ignore

    patches, extra_env = _sdk_patches(context, session_id)
    use_bundled = bool(getattr(settings, "dsh_use_bundled", True)) and _bundled_runtime_available()
    # 聊天 profile：市场安装的聊天型插件会同步到 settings.dsh_profile（默认 weftrix）。
    # 自带运行时也能加载外部 profile（其 package.json / cordis.patch.yml 需为明文），
    # 因此 profile 存在时优先使用，让市场插件对平台对话生效；
    # 缺失时退回运行时内置的 sdk profile，保证仍能正常对话。
    profile = settings.dsh_profile
    if use_bundled and not (settings.dsh_home / "profiles" / profile).is_dir():
        profile = "sdk"
    launch: tuple[str, ...] | None = None
    if not use_bundled:
        node, bin_js = _locate_dsh_launch()
        patch_args = tuple(arg for p in patches for arg in ("--patch", p))
        launch = (node, bin_js, "--profile", profile, *patch_args)
    mp = context.model_params
    cwd = settings.workspace / context.workspace_dir if context.workspace_dir else settings.workspace
    cwd.mkdir(parents=True, exist_ok=True)
    # SDK 内置适配器只识别 deepseek-official / deepseek-reasoner / deepseek-account；
    # 带 base_url 的外部端点（dashscope compatible-mode / volces ark / 自建 vLLM）
    # 统一映射为 custom，由 patch 注入配置；DeepSeek 路由保持原值，
    # 这样内置联网搜索才能按路由选中服务端搜索。
    sdk_provider = sdk_provider_name(mp)
    # base_url / api_key 会被 SDK 导出为 DEEPSEEK_BASE_URL / DEEPSEEK_API_KEY。
    # 只对 DeepSeek 路由传递；custom（自建 vLLM / 兼容端点）已由 patch 注入，
    # 若一并导出，内置搜索会拿模型端点拼 /v1/tools/search（404）并泄漏内部 Key。
    is_deepseek_route = sdk_provider in _DEEPSEEK_MODEL_ROUTES
    config = DeepSeekHarnessConfig(
        provider=sdk_provider,
        model=mp.model,
        reasoning_effort=mp.reasoning_effort,
        max_tokens=mp.max_tokens,
        dsh_home=str(settings.dsh_home),
        cwd=str(cwd),
        profile=profile,
        # 自带运行时通过 SDK 的 profile/patches 参数注入；系统 CLI 走 _launch_args
        # 走 _launch_args 时 patch 由 --patch 传入，不再交给 SDK 处理
        patches=tuple(patches) if launch is None else (),
        base_url=mp.base_url if is_deepseek_route else None,
        api_key=mp.api_key if is_deepseek_route else None,
        initialize_timeout_seconds=_SDK_INIT_TIMEOUT,
        # 单轮上限：避免运行时不响应时无限挂起
        request_timeout_seconds=_SDK_REQUEST_TIMEOUT,
        env={
            "DSH_HOME": str(settings.dsh_home),
            "NO_COLOR": "1",
            # Node 22.1+ 编译缓存：首次冷启动后缓存字节码，后续会话少重复编译。
            "NODE_COMPILE_CACHE": str(settings.patches_dir.parent / "node-compile-cache"),
            **extra_env,
        },
    )
    if launch is None:
        # 自带单文件运行时：SDK 直接拉起 exe，无需 node / 全局 npm
        return DeepSeekHarness(config)
    return DeepSeekHarness(config, _launch_args=launch)


def _acquire_harness(context: RuntimeContext, session_id: str) -> _HarnessEntry:
    """按（会话 × 配置指纹）取用一个 harness；同会话并发运行排队等待。"""
    perf = os.environ.get("AIOPS_DSH_PERF") == "1"
    t0 = time.perf_counter()
    fingerprint = _sdk_fingerprint(context, session_id)
    if perf:
        print(f"[dsh-perf] fingerprint={time.perf_counter() - t0:.2f}s", flush=True)
    deadline = time.monotonic() + _SDK_ACQUIRE_TIMEOUT
    while True:
        with _pool_lock:
            _sweep_pool()
            entry = _pool.get(fingerprint)
            if entry is not None and not _entry_alive(entry):
                _close_entry(entry)
                _pool.pop(fingerprint, None)
                entry = None
            if entry is None:
                _evict_if_needed()
                dsh_session_id = f"{session_id}-{os.urandom(4).hex()}"
                entry = _HarnessEntry(
                    _build_harness(context, session_id), fingerprint, dsh_session_id
                )
                entry.busy = True
                _pool[fingerprint] = entry
                return entry
            if not entry.busy:
                entry.busy = True
                entry.released.clear()
                entry.last_used = time.monotonic()
                return entry
        if time.monotonic() > deadline:
            raise RuntimeError("同一会话存在正在执行的运行，请稍后重试")
        entry.released.wait(timeout=30.0)


def _release_harness(entry: _HarnessEntry, *, broken: bool = False) -> None:
    with _pool_lock:
        entry.busy = False
        entry.last_used = time.monotonic()
        if broken:
            _pool.pop(entry.fingerprint, None)
            _close_entry(entry)
        entry.released.set()


def _shutdown_pool() -> None:
    with _pool_lock:
        entries = list(_pool.values())
        _pool.clear()
    for entry in entries:
        _close_entry(entry)


def reset_harness_pool() -> None:
    """插件变更后清空空闲的会话进程池。

    工具只在子进程启动时注册，已运行的会话不会感知新插件；清掉空闲进程后
    下一轮对话会重新拉起运行时并加载最新 profile。执行中的会话保持不变，
    避免打断正在进行的回答。
    """
    with _pool_lock:
        idle = [entry for entry in _pool.values() if not entry.busy]
        for entry in idle:
            _pool.pop(entry.fingerprint, None)
    for entry in idle:
        _close_entry(entry)
    reset_sdk_cooldown()


atexit.register(_shutdown_pool)


class _SdkHarness:
    """真实 deepseek-harness SDK 驱动：系统 node + weftrix profile + 会话进程池。"""

    def __init__(self, context: RuntimeContext):
        self.context = context

    async def run(
        self,
        session_id: str,
        blocks: list[ContentBlock],
        on_event: EventCallback | None = None,
    ) -> RunResult:
        # 每轮刷新桥接清单：权限预设 / 工作区可能在复用同一 harness 进程时已变化
        perf = os.environ.get("AIOPS_DSH_PERF") == "1"
        t_prep = time.perf_counter()
        if bridge_enabled(self.context):
            write_manifest(self.context, session_id)
        t_manifest = time.perf_counter()
        loop = asyncio.get_running_loop()
        entry = await loop.run_in_executor(None, _acquire_harness, self.context, session_id)
        if perf:
            print(
                f"[dsh-perf] manifest={t_manifest - t_prep:.2f}s "
                f"acquire={time.perf_counter() - t_manifest:.2f}s",
                flush=True,
            )
        notifications: list[dict[str, Any]] = []
        # 工具 callId → 工具名（tool/result 事件只带 callId），并把桥接前缀还原成平台工具名
        call_names: dict[str, str] = {}
        reasoning_parts: list[str] = []
        mp = self.context.model_params

        def _normalize(event: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
            """dsh 会话事件 → 平台事件契约（与本地运行时一致，前端/轨迹/外部 SSE 通用）。"""
            etype = str(event.get("type") or "")
            data = event.get("data") if isinstance(event.get("data"), dict) else {}

            if etype == "assistant/message":
                message = data.get("message") if isinstance(data.get("message"), dict) else {}
                out: list[tuple[str, dict[str, Any]]] = []
                for block in message.get("content") or []:
                    if not isinstance(block, dict):
                        continue
                    text = str(block.get("text") or "")
                    if not text:
                        continue
                    if block.get("type") == "reasoning":
                        reasoning_parts.append(text)
                        out.append(("message/reasoning/delta", {"text": text}))
                    elif block.get("type") == "text":
                        out.append(("message/delta", {"text": text}))
                usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
                if usage:
                    prompt_tokens = int(usage.get("inputTokens") or 0)
                    completion_tokens = int(usage.get("outputTokens") or 0)
                    if prompt_tokens or completion_tokens:
                        out.append(
                            (
                                "turn/usage",
                                {
                                    "model": mp.model,
                                    "prompt_tokens": prompt_tokens,
                                    "completion_tokens": completion_tokens,
                                    "total_tokens": int(usage.get("totalTokens") or 0)
                                    or prompt_tokens + completion_tokens,
                                },
                            )
                        )
                return out

            if etype == "tool/call":
                call_id = str(data.get("callId") or "")
                name = _platform_tool_name(str(data.get("name") or ""))
                if call_id:
                    call_names[call_id] = name
                raw = data.get("arguments")
                try:
                    args = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
                except json.JSONDecodeError:
                    args = {"raw": raw}
                # 工具调用前收回过程叙述（与前端 message/reset 语义一致）
                return [
                    ("message/reset", {}),
                    ("tool/call", {"tool": name, "arguments": args, "call_id": call_id}),
                ]

            if etype == "tool/result":
                message = data.get("message") if isinstance(data.get("message"), dict) else {}
                call_id = str(
                    message.get("toolCallId")
                    or (message.get("source") or {}).get("callId")
                    or ""
                )
                name = call_names.get(call_id) or _platform_tool_name(str(data.get("name") or ""))
                parts = [
                    str(block.get("text") or "")
                    for block in message.get("content") or []
                    if isinstance(block, dict)
                ]
                return [
                    (
                        "tool/result",
                        {
                            "tool": name or "unknown",
                            "is_error": bool(message.get("isError")),
                            "content": "\n".join(p for p in parts if p),
                        },
                    )
                ]

            return []

        def _on_notification(n: Any) -> None:
            method = getattr(n, "method", "")
            payload = getattr(n, "payload", None) or {}
            if method != "session.event":
                return
            event = payload.get("event")
            if not isinstance(event, dict):
                return
            sid = payload.get("sessionId")
            record = {**event, "session_id": sid} if sid else dict(event)
            notifications.append(record)
            # 只看「用户可见」的产出：dsh 会发送 session.status 等无展示意义的事件，
            # 仅凭 notifications 非空无法判断运行是否真的开始工作。
            if on_event is None:
                activity["visible"] = True
                return
            emitted = _normalize(record)
            if emitted:
                activity["visible"] = True
            for kind, body in emitted:
                loop.call_soon_threadsafe(on_event, kind, body)

        if on_event is not None:
            loop.call_soon_threadsafe(
                on_event, "turn/start", {"provider": mp.provider, "model": mp.model}
            )

        # 初始化是否已完成：Session.run 内部使用无超时的队列等待，
        # 运行时不响应时会在 subscription.next() 永久阻塞，必须由平台侧兜底。
        state = {"ready": False}
        activity = {"visible": False}

        def _run() -> Any:
            from deepseek_harness import Session  # type: ignore

            perf = os.environ.get("AIOPS_DSH_PERF") == "1"
            started = time.perf_counter()
            entry.harness.start()  # 幂等：首轮在此拉起子进程并 initialize
            state["ready"] = True
            started_ready = time.perf_counter()

            prompt_blocks = blocks
            notes: list[str] = []
            if not entry.history_seeded:
                # 进程重建后无法 resume，用平台侧历史补一段上下文，避免“失忆”；
                # 但若本次人设（Preset / 插件指令）已变化，旧历史会把模型拉回旧人设，
                # 因此只在人设未变化时补历史。
                persona = _persona_key(self.context)
                with _persona_lock:
                    previous = _persona_seen.get(session_id)
                    _persona_seen[session_id] = persona
                # 用户明确发起全新任务时不要灌入旧任务历史，避免错误继承
                if (previous is None or previous == persona) and (
                    getattr(self.context, "followup_intent", "unknown") != "new_task"
                ):
                    note = _history_note(session_id)
                    if note:
                        notes.append(note)
                entry.history_seeded = True

            # 每轮都注入结构化任务状态：SDK harness 自身只保留对话文本，
            # 不包含平台侧的工具参数 / 结果 / 失败信息，追加要求时容易重新规划。
            task_note = (getattr(self.context, "task_prompt", "") or "").strip()
            if task_note:
                notes.append(task_note)
            if notes:
                prompt_blocks = [{"type": "text", "text": "\n\n".join(notes)}, *blocks]

            result = Session(entry.harness, entry.dsh_session_id).run(
                prompt_blocks, on_notification=_on_notification
            )
            if perf:
                print(
                    f"[dsh-perf] start={started_ready - started:.2f}s "
                    f"run={time.perf_counter() - started_ready:.2f}s session={session_id}",
                    flush=True,
                )
            return result

        broken = False
        interrupted = False
        startup_timeout = False
        turn_timeout = False

        async def _run_in_executor() -> Any:
            return await loop.run_in_executor(None, _run)

        run_task = loop.create_task(_run_in_executor())

        async def _cancel_watchdog() -> None:
            """后台监听 cancel_event，触发后取消 SDK 执行任务。"""
            ce = self.context.cancel_event
            if ce is None:
                return
            # asyncio.Event.wait() 是协程安全的；Event 跨线程 set 也没问题
            try:
                await ce.wait()
            except asyncio.CancelledError:
                return
            nonlocal interrupted
            interrupted = True
            if not run_task.done():
                run_task.cancel()

        async def _stall_watchdog() -> None:
            """兜底运行时不响应：初始化完成后迟迟没有事件，或整轮超过上限。

            SDK 的 Session.run 在 subscription.next() 上无超时阻塞，
            dsh 运行时卡住时平台会永久等待；这里主动取消并回收子进程。
            """
            nonlocal startup_timeout, turn_timeout
            while not state["ready"]:
                if run_task.done():
                    return
                await asyncio.sleep(0.2)
            first_deadline = time.monotonic() + _SDK_FIRST_EVENT_TIMEOUT
            while not activity["visible"]:
                if run_task.done():
                    return
                if time.monotonic() >= first_deadline:
                    startup_timeout = True
                    run_task.cancel()
                    return
                await asyncio.sleep(0.2)
            deadline = time.monotonic() + _SDK_REQUEST_TIMEOUT
            while not run_task.done():
                if time.monotonic() >= deadline:
                    turn_timeout = True
                    run_task.cancel()
                    return
                await asyncio.sleep(0.5)

        watchdog = loop.create_task(_cancel_watchdog())
        stall_watchdog = loop.create_task(_stall_watchdog())

        try:
            result = await run_task
        except asyncio.CancelledError:
            if startup_timeout:
                broken = True
                detail = _harness_diagnostics(entry)
                if detail:
                    logger.warning("SDK 运行时无响应，stderr 尾部：\n%s", detail)
                raise SdkStartupError(
                    f"SDK 运行时初始化完成后 {_SDK_FIRST_EVENT_TIMEOUT:.0f}s 内没有任何响应"
                    + (f"\n{detail}" if detail else "")
                ) from None
            if turn_timeout:
                broken = True
                raise TimeoutError(
                    f"SDK 会话超过 {_SDK_REQUEST_TIMEOUT:.0f}s 未完成，已中止本轮"
                ) from None
            interrupted = True
            result = None  # SDK 已被中断，结果不可信
        except Exception as exc:
            broken = True  # 运行异常的进程可能状态损坏，回收重建
            # 尚无任何可见产出时，启动/通信失败可以安全回退本地运行时；
            # 已经输出过内容则照常抛错，避免重复回答。
            if not activity["visible"] and _sdk_startup_failure(exc):
                raise SdkStartupError(str(exc)) from exc
            raise
        finally:
            watchdog.cancel()
            stall_watchdog.cancel()
            for task in (watchdog, stall_watchdog):
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            _release_harness(entry, broken=broken or interrupted)

        final_response = ""
        finish_reason = "interrupted" if interrupted else None
        if result is not None:
            final_response = str(getattr(result, "final_response", "") or "")
            if not interrupted:
                finish_reason = getattr(result, "finish_reason", None)
        return RunResult(
            session_id=session_id,
            final_response=final_response,
            reasoning="".join(reasoning_parts),
            finish_reason=finish_reason,
            events=[e if isinstance(e, dict) else {"raw": str(e)} for e in getattr(result, "events", [])] if result else [],
            notifications=notifications,
        )

    async def close(self) -> None:
        """SDK 模式不关闭子进程：归还进程池，由空闲超时 / LRU 自动回收。"""
