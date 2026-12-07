"""运行管理器：在后台执行 dsh run，分发轨迹事件到 SSE 订阅者并持久化。

职责边界：
- API 层只负责收参/落消息/启动 run；本模块负责执行与事件分发。
- 事件先持久化（TraceEvent，带 run 内递增 seq），再广播给在线订阅者；
  SSE 断线重连时可凭已持久事件无缝补齐。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from ..models import Message, TraceEvent
from . import chat_mode_guard
from .agent_team import (
    agent_teams_plugin_enabled,
    failover_candidates,
    failover_policy,
    get_agent_team_config,
    run_team,
    should_activate_team,
)
from .dsh_runtime import (
    ContentBlock,
    DshRuntime,
    RunResult,
    RuntimeContext,
    builtin_web_in_use,
)
from .model_failover import classify_error

logger = logging.getLogger(__name__)

TERMINAL_EVENTS = {"run/end", "error"}

# 流式增量事件（逐 token 推送）逐条 commit 在 SQLite 上有明显写放大：
# 长回答或多 Agent 并发的单次运行可达上万条。这里合并为批量提交，
# 遇到非增量事件（tool/turn/status/run 结束）立即提交，保证可回放。
_DEFER_COMMIT_EVENTS = {"message/delta", "message/reasoning/delta", "agent/delta"}
_DEFER_COMMIT_BATCH = 32

# 每条助手消息最多保留的知识库来源文档数 / 单文档片段数与片段长度
_MAX_KB_SOURCES = 8
_MAX_KB_CHUNKS = 3
_MAX_KB_CHUNK_CHARS = 1200
# RAGFlow 片段用 \u0001 等控制字符充当空格，预览前统一替换
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

# 工具结果里的文件路径：office__* / fs__write_file 都会回传「文件路径：xxx」
_FILE_PATH_RE = re.compile(r"(?:文件路径|保存路径|已创建文件|已更新文件)[：:]\s*([^\s（(]+)")
# 会产生可交付文档的工具前缀：命中后自动在回复末尾补预览/下载卡片
_DOC_TOOL_PREFIXES = ("office__",)
_DOC_WRITE_TOOLS = {"fs__write_file"}
# 只有这些扩展名才补「预览 + 下载」卡片，避免脚本等中间文件干扰回复
_DOC_EXTS = (".docx", ".xlsx", ".pptx", ".pdf", ".md", ".csv", ".txt")


def _doc_links_suffix(files: dict[str, dict[str, str]], text: str) -> str:
    """为已生成文档补 Markdown 链接：前端会渲染成「预览 + 下载」文档卡片。

    模型经常忘记在回复里带下载链接，这里在机制层兜底：只要本轮真实生成了
    文档，就在回答末尾附上链接，保证用户始终能在线预览并下载。
    """
    if not files:
        return ""
    lines = [
        f"- [下载 {meta['name']}]({meta['url']})"
        for rel, meta in files.items()
        if meta.get("url") and meta["url"] not in (text or "")
    ]
    if not lines:
        return ""
    return "\n\n**生成的文件（支持在线预览与下载）**\n" + "\n".join(lines)


def _llm_failure_detail(result: RunResult) -> str:
    """从 SDK 的 turn/end 事件里取出模型调用失败的真实原因。

    SDK 只把失败写成 ``finish_reason=error``，具体错误（HTTP 状态、
    上下文超限、拒绝原因等）保存在最后一个 ``turn/end`` 事件的
    ``data.reason.error`` 中；不透出这段信息，用户只会看到模型失败前的
    半截输出，难以定位问题。
    """
    for event in reversed(getattr(result, "events", None) or []):
        if not isinstance(event, dict) or event.get("type") != "turn/end":
            continue
        data = event.get("data")
        reason = data.get("reason") if isinstance(data, dict) else None
        if not isinstance(reason, dict) or reason.get("kind") != "error":
            continue
        failure = reason.get("error")
        if not isinstance(failure, dict):
            return ""
        message = str(failure.get("message") or "").strip()
        code = str(failure.get("code") or "").strip()
        status = failure.get("status")
        prefix = " · ".join(str(item) for item in (code, status) if item not in (None, ""))
        return f"{prefix}: {message}" if prefix and message else (message or prefix)
    return ""


def _llm_error_hint(detail: str) -> str:
    """按失败详情给出可执行的排查建议，避免所有错误都归咎于 API Key。"""
    lowered = detail.lower()
    if any(
        keyword in lowered
        for keyword in ("context length", "input tokens", "maximum context", "too long")
    ):
        return "上下文已超出模型可受理范围：请新建会话减少上下文，或为该模型调小「最大输出 Token」后重试。"
    if any(
        keyword in lowered
        for keyword in ("401", "403", "unauthorized", "api key", "invalid_api_key")
    ):
        return "请检查该模型的 API Key / 端点配置，或在顶部切换其他模型后重试。"
    if "malformed_response" in lowered or (
        "tool call" in lowered and "json" in lowered
    ):
        return (
            "模型返回的工具调用参数不是合法 JSON（常见于小参数 / 量化模型，"
            "或输出被「最大输出 Token」截断）。平台会把参数错误回传给模型重试；"
            "若反复出现，请在「设置 → 模型配置」调大该模型的最大输出 Token，"
            "把长文件写入拆成多次，或切换到 Function Calling 更稳定的模型。"
            "同时请检查模型服务状态与端点配置。"
        )
    return "请检查模型服务状态与端点配置，稍后重试，或在顶部切换其他模型。"


async def _run_single_with_failover(
    db: Session,
    state: Any,
    context: RuntimeContext,
    blocks: list[ContentBlock],
    emit: Callable[[str, dict[str, Any]], None],
    config: Any,
    *,
    error_getter: Callable[[], dict[str, Any] | None] | None = None,
) -> tuple[Any, RunResult]:
    """单 Agent 运行：主模型失败且未产生副作用时，按配置切换备用模型。

    返回（实际使用的模型参数, 运行结果）。未启用故障切换时行为与 0.1.0 一致。
    """
    from .model_failover import Candidate

    policy = failover_policy(config)
    candidates: list[Any] = []
    if policy.enabled:
        try:
            candidates = failover_candidates(db, config, context.model_params)
        except Exception:  # noqa: BLE001 - 读取备用模型失败时退化为单模型
            logger.exception("读取备用模型失败，使用单模型运行")
    if not candidates:
        candidates = [Candidate(params=context.model_params, label="主模型")]

    used = context.model_params
    result: RunResult | None = None
    for idx, cand in enumerate(candidates):
        if idx > 0:
            # 换模型重跑前清空已流出的半截正文
            emit("message/reset", {})
        used = cand.params
        attempt_context = (
            context
            if cand.params is context.model_params
            else replace(context, model_params=cand.params)
        )
        # 注入取消事件：运行时流式 chunk 间会检查，提前返回 interrupted
        attempt_context.cancel_event = state.cancel_event
        start_len = len(state.buffer)
        result = await DshRuntime(attempt_context).run(
            state.session_id, blocks, on_event=emit
        )
        if result.finish_reason != "error":
            if idx > 0:
                emit(
                    "model/selected",
                    {
                        "model": used.model,
                        "provider": used.provider,
                        "switched": True,
                        "attempt": idx + 1,
                    },
                )
            return used, result

        detail = _llm_failure_detail(result)
        if not detail and error_getter is not None:
            detail = str((error_getter() or {}).get("message") or "")
        verdict = classify_error(detail)
        # 已经产生工具调用（可能有副作用）时不再整体重跑，避免重复执行
        side_effect = any(
            isinstance(event, dict) and event.get("event_type") == "tool/call"
            for event in state.buffer[start_len:]
        )
        if side_effect:
            logger.warning("模型 %s 调用失败但已产生工具调用，跳过故障切换", used.model)
            break
        if idx >= len(candidates) - 1:
            break
        nxt = candidates[idx + 1]
        emit(
            "model/failover",
            {
                "from_model": used.model,
                "from_provider": used.provider,
                "to_model": nxt.params.model,
                "to_provider": nxt.params.provider,
                "to_label": nxt.label,
                "kind": verdict.kind,
                "retryable": verdict.retryable,
                "reason": verdict.message,
            },
        )
        logger.warning(
            "模型 %s 调用失败（%s），切换备用模型 %s",
            used.model,
            verdict.kind,
            nxt.params.model,
        )
    return used, result  # type: ignore[return-value]


def _merge_kb_sources(collected: list[dict[str, Any]], raw: Any) -> None:
    """把 kb_search 工具结果按「知识库 + 文档」聚合，供前端展示来源与预览。

    结果形如 ``[{"content", "score", "source", "dataset", "citation"}]``；
    正文带 `【知识库：X｜文档：Y】` 前缀，预览时去掉前缀只保留片段原文。
    """
    if not isinstance(raw, str) or not raw.strip():
        return
    try:
        hits = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return
    if not isinstance(hits, list):
        return
    index = {(item["dataset"], item["source"]): item for item in collected}
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        dataset = str(hit.get("dataset") or "").strip()
        source = str(hit.get("source") or "").strip()
        citation = str(hit.get("citation") or "").strip()
        content = str(hit.get("content") or "")
        if citation and content.startswith(f"【{citation}】"):
            content = content[len(f"【{citation}】") :].lstrip("\n")
        content = _CTRL_CHARS_RE.sub(" ", content)
        key = (dataset, source)
        item = index.get(key)
        if item is None:
            if len(collected) >= _MAX_KB_SOURCES:
                continue
            item = {
                "dataset": dataset,
                "source": source,
                "citation": citation,
                # 文档 id：前端点击来源时拉取原文做 PDF/Word 原格式预览
                "doc_id": str(hit.get("doc_id") or ""),
                "chunks": [],
            }
            index[key] = item
            collected.append(item)
        elif not item.get("doc_id") and hit.get("doc_id"):
            item["doc_id"] = str(hit["doc_id"])
        if len(item["chunks"]) >= _MAX_KB_CHUNKS:
            continue
        item["chunks"].append(
            {"content": content[:_MAX_KB_CHUNK_CHARS], "score": hit.get("score")}
        )


_WEB_PROMPT_SNIPPET_CHARS = 400


def _web_context_prompt(results: list[dict[str, Any]]) -> str:
    """把联网结果拼成系统提示词片段：要求模型优先采用并标注链接。"""
    lines = ["", "【联网搜索】以下是平台刚刚检索到的实时网页结果（按相关度排序）："]
    for index, item in enumerate(results, 1):
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        snippet = str(item.get("snippet") or "").strip()[:_WEB_PROMPT_SNIPPET_CHARS]
        date = str(item.get("published_at") or "").strip()[:10]
        suffix = f"（{date}）" if date else ""
        lines.append(f"{index}. {title}{suffix} — {url}")
        if snippet:
            lines.append(f"   {snippet}")
    lines.append(
        "回答要求：优先采用上述实时结果并覆盖过时认知；引用时用 Markdown 链接标注来源，"
        "格式为 [标题](URL)；结果不足以回答时明确说明，不要编造链接或事实。"
    )
    return "\n".join(lines)


# 知识库前置检索（参考 WeKnora：绑定知识库后「先检索再回答」，不依赖模型主动调工具）
_KB_PREFETCH_TOP_K = 4
_KB_PROMPT_CHUNK_CHARS = 800
# 检索失败后的冷却窗口（秒）：知识库服务不可用时跳过前置检索，避免每条消息都等超时；
# 知识库配置保存 / 连接测试会立即清除冷却（reset_kb_failure_cache）
_KB_FAIL_COOLDOWN_S = 300.0
_kb_fail_at: dict[str, float] = {}


def reset_kb_failure_cache() -> None:
    """清除知识库检索失败冷却，下一次对话重新尝试前置检索。"""
    _kb_fail_at.clear()


def _kb_context_prompt(hits: list[dict[str, Any]], *, citation: bool) -> str:
    """把前置检索命中的知识库片段拼成系统提示词片段。

    citation=False 时去掉片段正文里的来源前缀，并要求模型不要标注出处。
    """
    lines = [
        "",
        "【知识库检索】以下是平台刚从预设绑定的知识库中检索到的相关片段（按相关度排序）：",
    ]
    for index, hit in enumerate(hits, 1):
        content = str(hit.get("content") or "").strip()
        if not citation:
            # 关闭「输出来源引用」时去掉正文前缀【知识库：…｜文档：…】
            citation_text = str(hit.get("citation") or "").strip()
            prefix = f"【{citation_text}】"
            if citation_text and content.startswith(prefix):
                content = content[len(prefix) :].lstrip("\n")
        lines.append(f"{index}. {content[:_KB_PROMPT_CHUNK_CHARS]}")
    if citation:
        lines.append(
            "回答要求：优先依据上述片段回答；引用片段内容时必须在引用处标注来源，"
            "格式为「【知识库：<知识库名>｜文档：<文档名>】」（取片段开头的来源前缀）；"
            "片段不足以回答时可调用 kb_search 深入检索，仍不足时如实说明，不要编造。"
        )
    else:
        lines.append(
            "回答要求：优先依据上述片段回答；不要标注知识库来源；"
            "片段不足以回答时可调用 kb_search 深入检索，仍不足时如实说明，不要编造。"
        )
    return "\n".join(lines)


async def _prefetch_kb_search(
    db: Session,
    context: RuntimeContext,
    query: str,
    emit: Callable[[str, dict[str, Any]], None],
) -> list[dict[str, Any]]:
    """运行前知识库前置检索：Chat / Agent 模式都把命中片段注入系统提示词。

    Chat 模式没有工具调用，不前置检索就无法使用绑定知识库；
    Agent 模式下即使模型不主动调用 kb_search，也能基于真实片段回答（WeKnora 行为）。
    返回命中列表（复用 kb_search 的输出结构），供 kb_sources 落库。
    """
    from .platform_capabilities import kb_search as kb_search_cap, kb_scope

    dataset_id = getattr(context, "kb_dataset_id", None)
    if not dataset_id or not (query or "").strip():
        return []
    text = query.strip()[:512]
    scope_name = context.kb_dataset_name or dataset_id
    # 检索失败冷却：第三方知识库不可用时，避免每条消息都等一次连接超时（约 0.6-1s）
    if time.monotonic() - _kb_fail_at.get(dataset_id, 0.0) < _KB_FAIL_COOLDOWN_S:
        emit("kb/search/skip", {"dataset": scope_name, "reason": "知识库最近检索失败，本轮已跳过"})
        return []
    emit("kb/search/start", {"query": text[:200], "dataset": scope_name})

    def _run() -> list[dict[str, Any]]:
        # kb_search 依据 kb_scope 上下文决定检索范围，第三方库内部走同步 HTTP
        with kb_scope(dataset_id, context.kb_dataset_name):
            return kb_search_cap({"question": text, "top_k": _KB_PREFETCH_TOP_K})

    try:
        hits = await asyncio.to_thread(_run)
    except ValueError as exc:  # 未绑定知识库 / 配置缺失等业务错误
        _kb_fail_at[dataset_id] = time.monotonic()
        emit("kb/search/error", {"message": str(exc)})
        return []
    except Exception:  # noqa: BLE001 - 检索是增强能力，失败不阻断对话
        logger.exception("知识库前置检索失败，已跳过")
        _kb_fail_at[dataset_id] = time.monotonic()
        emit("kb/search/error", {"message": "知识库检索失败，已跳过本轮检索"})
        return []
    _kb_fail_at.pop(dataset_id, None)
    emit(
        "kb/search",
        {
            "query": text[:200],
            "dataset": scope_name,
            "total": len(hits),
            "sources": sorted({str(h.get("source") or "") for h in hits if h.get("source")}),
        },
    )
    if hits:
        context.system_prompt = (
            f"{context.system_prompt.rstrip()}"
            f"{_kb_context_prompt(hits, citation=bool(context.citation_enabled))}"
        ).strip()
    return hits


_WEB_QUERY_PREFIX = re.compile(
    r"^\s*(?:请|麻烦|帮我|帮忙)?\s*(?:联网搜索|联网查询|网上搜索|网络搜索|搜索一下|搜一下|搜索|查询一下|查一下|查询|检索)\s*(?:一下)?\s*[:：,，]?\s*"
)
_WEB_QUERY_SUFFIX = re.compile(
    r"[，,;；。]\s*(?:并|然后|再)?\s*(?:给出|列出|注明|标注|说明|告诉|回答|附上|提供).*$"
)


def _web_query(text: str) -> str:
    """把「联网搜索 XXX，并给出来源」这类指令收敛成真正的检索词。

    预处理检索的查询直接决定结果质量；把口头指令整体当查询会命中「联网」等泛化词。
    """
    query = (text or "").strip()
    query = _WEB_QUERY_PREFIX.sub("", query).strip()
    query = _WEB_QUERY_SUFFIX.sub("", query).strip()
    return (query or (text or "").strip())[:200]


# 寒暄 / 确认类输入：没有任何检索价值，前置检索只会白白增加 2~4s 等待
_TRIVIAL_INPUT = re.compile(
    r"^(?:你好|您好|hi|hello|嗨|哈喽|在吗|在不在|谢谢|多谢|感谢|thanks|thank you|ok|okay|"
    r"好的|好|收到|嗯+|测试|test)[\s!！。.?？,，~～]*$",
    re.IGNORECASE,
)


def _is_trivial_query(text: str) -> bool:
    """极短或纯寒暄输入跳过前置检索（联网 / 知识库）。"""
    stripped = (text or "").strip()
    if len(stripped) <= 2:
        return True
    return bool(_TRIVIAL_INPUT.match(stripped))


async def _prefetch_web_search(
    db: Session,
    context: RuntimeContext,
    query: str,
    emit: Callable[[str, dict[str, Any]], None],
) -> list[dict[str, Any]]:
    """运行前预检索：Chat 模式没有工具，通过注入提示词提供实时信息。"""
    from .web_search import WebSearchError, get_config, provider_label, search

    text = _web_query(query)
    if not text:
        return []
    emit("web/search/start", {"query": text[:200]})
    # DB 读取留在事件循环线程，避免 SQLite 会话跨线程使用
    cfg = get_config(db)
    if not cfg.enabled:
        message = (
            "Chat 模式不支持内置联网工具，已跳过联网搜索；切换到 Agent 模式可使用内置联网搜索。"
            if (context.mode or "agent") == "chat"
            else "联网搜索未启用：平台搜索引擎未开启，且内置搜索缺少可用凭据（DeepSeek API Key）"
        )
        emit("web/search/error", {"message": message})
        return []
    snapshot = {
        "provider": cfg.provider,
        "api_key": cfg.api_key,
        "base_url": cfg.base_url,
        "proxy_url": cfg.proxy_url,
        "max_results": cfg.max_results,
        "include_date": cfg.include_date,
        "timeout_s": cfg.timeout_s,
        "blacklist": list(cfg.blacklist or []),
    }
    try:
        results = await asyncio.to_thread(search, snapshot, text)
    except WebSearchError as exc:
        emit("web/search/error", {"message": str(exc)})
        return []
    except Exception:  # noqa: BLE001 - 联网是增强能力，失败不阻断对话
        logger.exception("联网搜索失败，已跳过")
        emit("web/search/error", {"message": "联网搜索失败，已跳过本轮检索"})
        return []
    emit(
        "web/search",
        {
            "query": text[:200],
            "provider": snapshot["provider"],
            "provider_label": provider_label(snapshot["provider"]),
            "total": len(results),
            "results": results,
        },
    )
    if results:
        context.system_prompt = (
            f"{context.system_prompt.rstrip()}{_web_context_prompt(results)}"
        ).strip()
    return results


def _interrupted_output(buffer: list[dict[str, Any]]) -> tuple[str, str]:
    """回放已发事件，还原被中断前的正文与推理，避免停止后已生成内容丢失。"""
    texts: list[str] = []
    reasonings: list[str] = []
    for event in buffer:
        event_type = event.get("event_type")
        payload = event.get("payload") or {}
        if event_type == "message/reset":
            texts.clear()
        elif event_type == "message/delta":
            texts.append(str(payload.get("text") or ""))
        elif event_type == "message/reasoning/delta":
            reasonings.append(str(payload.get("text") or ""))
    return "".join(texts), "".join(reasonings)


@dataclass
class RunState:
    run_id: str
    session_id: str
    seq: int = 0
    done: bool = False
    # 本轮运行的真实开始时间（epoch 秒）：页面刷新/切页后恢复计时用
    started_at: float = field(default_factory=time.time)
    # 用户通过前端「停止生成」按钮触发取消；后台任务每轮检查该事件
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    # 后台执行任务：取消时直接 cancel，避免模型请求/工具阻塞期间停不下来
    task: asyncio.Task | None = None
    # 已请求取消：立即从「推理中」列表移除，后台任务收尾后置 done
    cancelled: bool = False
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    buffer: list[dict[str, Any]] = field(default_factory=list)  # 已发事件（供迟到订阅者补齐）
    result: RunResult | None = None  # 完成后保留结果，供同步调用方读取
    # 事件发射器：MCP 桥接子进程回调（ask_user）时据此把卡片推给前端
    emit: Callable[[str, dict[str, Any]], None] | None = None
    # 前端「团队协作」开关：本次运行强制走多 Agent（仍受全局开关约束）
    team: bool = False
    # 轨迹事件落库失败次数：数据库瞬时不可用时不阻断对话，仅降级为内存事件
    persist_errors: int = 0
    # 已累积但尚未提交的流式增量事件数（合并提交降低 SQLite 写放大）
    pending_delta_events: int = 0


class RunManager:
    def __init__(self) -> None:
        self._runs: dict[str, RunState] = {}

    # ---------------------------------------------------------- 生命周期
    async def start_run(
        self,
        session_factory: sessionmaker,
        session_id: str,
        blocks: list[ContentBlock],
        context: RuntimeContext,
        *,
        team: bool = False,
    ) -> str:
        """启动一次后台运行，立即返回 run_id。team=True 表示本次强制走多 Agent。"""
        run_id = uuid.uuid4().hex
        state = RunState(run_id=run_id, session_id=session_id, team=team)
        self._runs[run_id] = state
        # 注入后台任务专用的 DB 会话工厂（本地运行时调用 MCP 工具时使用）
        context.session_factory = session_factory
        state.task = asyncio.create_task(self._execute(session_factory, state, blocks, context))
        return run_id

    async def run_to_completion(
        self,
        session_factory: sessionmaker,
        session_id: str,
        blocks: list[ContentBlock],
        context: RuntimeContext,
    ) -> RunResult | None:
        """同步等待一次运行完成并返回结果（告警诊断复用）。

        轨迹事件仍会持久化到 TraceEvent，可在轨迹页回放。
        """
        run_id = uuid.uuid4().hex
        state = RunState(run_id=run_id, session_id=session_id)
        self._runs[run_id] = state
        context.session_factory = session_factory
        await self._execute(session_factory, state, blocks, context)
        return state.result

    def subscribe(self, run_id: str) -> tuple[asyncio.Queue, list[dict[str, Any]], bool]:
        """订阅运行事件；返回 (队列, 已缓冲事件, 是否已结束)。"""
        state = self._runs[run_id]
        queue: asyncio.Queue = asyncio.Queue()
        state.subscribers.append(queue)
        return queue, list(state.buffer), state.done

    def unsubscribe(self, run_id: str, queue: asyncio.Queue) -> None:
        state = self._runs.get(run_id)
        if state and queue in state.subscribers:
            state.subscribers.remove(queue)

    def is_done(self, run_id: str) -> bool:
        state = self._runs.get(run_id)
        return bool(state and state.done)

    def active_run_for(self, session_id: str) -> RunState | None:
        """返回会话中仍在执行的最近一次运行，用于页面刷新/切页后重新订阅。"""
        for state in reversed(list(self._runs.values())):
            if state.session_id == session_id and not state.done and not state.cancelled:
                return state
        return None

    def active_runs(self) -> list[RunState]:
        """当前仍在执行的全部运行（新→旧），供侧边栏标记「推理中」。"""
        return [
            state
            for state in reversed(list(self._runs.values()))
            if not state.done and not state.cancelled
        ]

    def cancel_run(self, run_id: str, session_id: str | None = None) -> bool:
        """取消运行：置取消事件并直接取消后台任务，让模型请求立刻中断。

        返回 True 表示成功触发取消；False 表示 run 不存在、已结束或不属于该会话。
        取消后立即从「推理中」列表移除，避免侧边栏残留标记。
        """
        state = self._runs.get(run_id)
        if state is None or state.done:
            return False
        if session_id is not None and state.session_id != session_id:
            return False
        state.cancelled = True
        state.cancel_event.set()
        task = state.task
        if task is not None and not task.done():
            task.cancel()
        return True

    # ---------------------------------------------------------- 内部执行
    async def _execute(
        self,
        session_factory: sessionmaker,
        state: RunState,
        blocks: list[ContentBlock],
        context: RuntimeContext,
    ) -> None:
        db: Session = session_factory()
        runtime: DshRuntime | None = None
        # 本轮 token 累计：每轮模型请求都会 emit 一次 turn/usage（含多 Agent 成员）
        usage_totals: dict[str, int] = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }
        # 记录最近一次 error 事件明细，落库时作为错误卡片的详情
        error_payload: dict[str, Any] | None = None
        # 本轮是否已落库助手消息（异常兜底时避免重复写入）
        persisted = False
        # 本轮知识库检索命中的来源文档：随 tool/result 事件收集，最终随助手消息落库
        kb_sources: list[dict[str, Any]] = []
        # 本轮真实生成的文档（相对路径 → 元信息）：用于在回复末尾补预览/下载链接
        produced_files: dict[str, dict[str, str]] = {}

        def emit(event_type: str, payload: dict[str, Any]) -> None:
            """事件入口：递增 seq → 持久化 → 广播。"""
            nonlocal error_payload
            if event_type == "error":
                error_payload = dict(payload or {})
            if event_type == "tool/result" and not payload.get("is_error"):
                # 预设关闭「输出来源引用」时不收集来源，回答不展示出处标注
                if context.citation_enabled and "kb_search" in str(payload.get("tool") or ""):
                    _merge_kb_sources(kb_sources, payload.get("content"))
            # 文档类工具成功：记录相对路径，稍后自动补预览/下载链接。
            # 单 Agent 走 tool/result；多 Agent 成员的同类结果被包装为 agent/tool。
            is_doc_result = (
                event_type == "tool/result"
                or (event_type == "agent/tool" and payload.get("phase") == "result")
            )
            if is_doc_result and not payload.get("is_error"):
                tool_name = str(payload.get("tool") or "")
                if tool_name.startswith(_DOC_TOOL_PREFIXES) or tool_name in _DOC_WRITE_TOOLS:
                    match = _FILE_PATH_RE.search(str(payload.get("content") or ""))
                    if match:
                        rel = match.group(1).strip().strip("`")
                        if rel and rel.lower().endswith(_DOC_EXTS) and rel not in produced_files:
                            from .workspace_tools import download_url

                            produced_files[rel] = {
                                "name": rel.rsplit("/", 1)[-1],
                                "url": download_url(state.session_id, rel),
                            }
            if event_type == "turn/usage":
                for key in usage_totals:
                    usage_totals[key] += int(payload.get(key) or 0)
            state.seq += 1
            event = {"seq": state.seq, "event_type": event_type, "payload": payload}
            state.buffer.append(event)
            try:
                db.add(
                    TraceEvent(
                        session_id=state.session_id,
                        run_id=state.run_id,
                        seq=state.seq,
                        event_type=event_type,
                        payload=payload,
                    )
                )
                if event_type in _DEFER_COMMIT_EVENTS:
                    state.pending_delta_events += 1
                else:
                    state.pending_delta_events = 0
                if (
                    event_type not in _DEFER_COMMIT_EVENTS
                    or state.pending_delta_events >= _DEFER_COMMIT_BATCH
                ):
                    db.commit()
                    state.pending_delta_events = 0
            except Exception:  # noqa: BLE001 - 轨迹落库失败（如连接池瞬时耗尽）不能中断本轮对话
                state.persist_errors += 1
                state.pending_delta_events = 0
                if state.persist_errors == 1:
                    logger.exception("轨迹事件落库失败，本轮后续事件仅保留在内存并继续推送")
                try:
                    db.rollback()
                except Exception:  # noqa: BLE001
                    logger.warning("回滚轨迹会话失败", exc_info=True)
            for q in state.subscribers:
                q.put_nowait(event)

        state.emit = emit

        started_at = time.perf_counter()
        try:
            text_parts = [
                str(b.get("text") or "")
                for b in blocks
                if isinstance(b, dict) and b.get("type") == "text"
            ]
            # 多 Agent 协作：全局配置 + 命令/常开触发；任何异常都回退单 Agent
            raw_text = "\n".join(p for p in text_parts if p)
            team_cfg = get_agent_team_config(db)
            team_active, _team_goal = should_activate_team(team_cfg, raw_text, forced=state.team)
            if team_active and not agent_teams_plugin_enabled(db):
                team_active = False
            chat_mode = (context.mode or "agent") == "chat"
            # Chat 模式不进入多 Agent 协作（协作必然要调用工具）
            if chat_mode:
                team_active = False
            emit(
                "run/start",
                {
                    "run_id": state.run_id,
                    "session_id": state.session_id,
                    "input_preview": raw_text.strip()[:500],
                    "image_count": sum(
                        1 for b in blocks if isinstance(b, dict) and b.get("type") == "image"
                    ),
                    "file_count": sum(
                        1
                        for b in blocks
                        if isinstance(b, dict) and b.get("type") in ("file", "attachment")
                    ),
                    "mode": "chat" if chat_mode else ("team" if team_active else "agent"),
                    "team_enabled": bool(team_cfg.enabled),
                    # Auto 调度信息：前端在 header 处展示「Auto 选择了哪个模型 / 为什么」
                    "auto_routed": context.auto_routed,
                    "auto_model_name": context.auto_model_name,
                    "auto_choice": getattr(context, "auto_choice", None),
                    "auto_reason": getattr(context, "auto_reason", None),
                    "model": context.model_params.model,
                    "provider": context.model_params.provider,
                    # 本轮注入的长期记忆条数（0=记忆关闭或无相关记忆）
                    "memory_injected": context.memory_injected,
                    # 白盒化：本轮实际注入的记忆条目，前端据此展示「记忆已应用」抽屉
                    "memory_items": list(context.memory_items),
                    # 检索调试：召回评分、Token 消耗、未注入原因（Memory Center 使用）
                    "memory_debug": getattr(context, "memory_debug", {}) or {},
                },
            )
            # 多轮任务连续性白盒事件：记录本轮意图判定与注入的任务上下文规模，
            # 供前端排查 / 自动化测试核对（不改变 SSE 既有事件语义）。
            emit(
                "context/task",
                {
                    "intent": getattr(context, "followup_intent", "unknown"),
                    "needs_clarify": bool(getattr(context, "needs_clarify", False)),
                    "reuse_tool_results": bool(getattr(context, "reuse_tool_results", True)),
                    "task_steps": int(getattr(context, "task_step_count", 0) or 0),
                    "artifacts": int(getattr(context, "artifact_count", 0) or 0),
                    "task_prompt_chars": len(getattr(context, "task_prompt", "") or ""),
                },
            )
            # Chat 模式：由内置插件能力（chat-mode-guard）让智能体自己判断
            # 该提问是否需要写入/执行能力；命中时只提示切换 Agent，不进入模型正文生成
            mode_suggestion: dict[str, Any] | None = None
            if chat_mode and not getattr(context, "skip_mode_guard", False):
                mode_suggestion = await chat_mode_guard.detect_write_task(
                    db, context, raw_text
                )
            if mode_suggestion:
                emit("mode/suggest", mode_suggestion)
                emit("message/delta", {"text": mode_suggestion["message"]})

            # 联网搜索：优先由 dsh 内置 web 工具承担（开关已写入运行时 patch），
            # 此时不能再做平台预检索，否则会重复检索；Chat 模式 / 内置不可用时
            # 回退到平台预检索并注入实时结果。
            web_sources: list[dict[str, Any]] = []
            kb_prefetch_hits: list[dict[str, Any]] = []
            # 寒暄 / 极短输入不做前置检索：省掉联网 + 知识库两次往返，
            # 也避免把无关片段塞进提示词、拖慢首字返回
            skip_prefetch = _is_trivial_query(raw_text)
            web_task: asyncio.Task[list[dict[str, Any]]] | None = None
            kb_task: asyncio.Task[list[dict[str, Any]]] | None = None
            if (
                context.web_search
                and not mode_suggestion
                and raw_text.strip()
                and not builtin_web_in_use(context)
                and not skip_prefetch
            ):
                web_task = asyncio.create_task(
                    _prefetch_web_search(db, context, raw_text, emit)
                )

            # 知识库前置检索：预设绑定知识库时（Chat / Agent 都生效），
            # 生成前先检索并把命中片段注入系统提示词（参考 WeKnora「先检索再回答」）；
            # Agent 模式仍保留 kb_search 工具供模型深入检索
            if (
                context.kb_dataset_id
                and not mode_suggestion
                and raw_text.strip()
                and not skip_prefetch
            ):
                kb_task = asyncio.create_task(
                    _prefetch_kb_search(db, context, raw_text, emit)
                )

            # 两路检索彼此独立，并行执行后总耗时取较长的一路（通常省 1~3s）
            if web_task is not None:
                web_sources = await web_task
            if kb_task is not None:
                kb_prefetch_hits = await kb_task
                if kb_prefetch_hits and context.citation_enabled:
                    # 与 kb_search 工具结果同样聚合落库，前端展示来源与预览
                    _merge_kb_sources(kb_sources, json.dumps(kb_prefetch_hits, ensure_ascii=False))

            team_state: dict[str, Any] | None = None
            used_params = context.model_params
            if mode_suggestion:
                result = RunResult(
                    session_id=state.session_id,
                    final_response=mode_suggestion["message"],
                    reasoning="",
                    finish_reason="completed",
                    events=[],
                    notifications=[],
                )
            elif team_active:
                try:
                    outcome = await run_team(
                        state.session_id, state.run_id, blocks, context, team_cfg, emit
                    )
                    result = RunResult(
                        session_id=state.session_id,
                        final_response=outcome.final_response,
                        reasoning=outcome.reasoning,
                        finish_reason=outcome.finish_reason,
                        events=[],
                        notifications=[],
                    )
                    team_state = outcome.team_state
                except Exception as exc:  # noqa: BLE001 - 协作失败必须保证对话可用
                    logger.exception("多 Agent 协作失败，回退单 Agent")
                    emit("team/status", {"phase": "failed", "message": str(exc)})
                    emit("team_fallback", {"message": str(exc)})
                    team_active = False
            if not mode_suggestion and not team_active:
                # 单 Agent 也走主备模型：可恢复错误 / 鉴权失败自动切换备用模型
                used_params, result = await _run_single_with_failover(
                    db,
                    state,
                    context,
                    blocks,
                    emit,
                    team_cfg,
                    error_getter=lambda: error_payload,
                )
            state.result = result
            # 文档生成兜底：模型经常忘记输出下载链接，这里在机制层补一段
            # 「预览 + 下载」卡片（前端把该链接渲染成文档卡片），并实时下发。
            if result.finish_reason != "error":
                suffix = _doc_links_suffix(produced_files, result.final_response)
                if suffix:
                    result.final_response = f"{result.final_response.rstrip()}{suffix}"
                    emit("message/delta", {"text": suffix})
            # 整轮回复耗时（含推理/工具调用），随消息落库并下发 run/end
            duration_ms = int((time.perf_counter() - started_at) * 1000)

            # 助手回复落库：推理过程块在前，正文块/图片块在后（前端可折叠展示）
            assistant_blocks: list[dict[str, Any]] = []
            # 模式建议卡片在前：刷新后仍能看到「是否切换到 Agent 模式」
            if mode_suggestion:
                assistant_blocks.append(
                    {
                        "type": "mode_suggestion",
                        "reason": mode_suggestion["reason"],
                        "category": mode_suggestion["category"],
                        "text": mode_suggestion["text"],
                        "status": "pending",
                    }
                )
            if result.reasoning:
                assistant_blocks.append({"type": "reasoning", "text": result.reasoning})
            if result.final_response:
                assistant_blocks.append({"type": "text", "text": result.final_response})
            # 联网搜索来源（标题 + URL + 摘要）随消息落库，前端渲染可点击的来源卡片
            if web_sources:
                assistant_blocks.append({"type": "web_sources", "items": web_sources})
            # 知识库来源（文档 + 命中片段）随消息落库：前端渲染来源标记并支持点击预览
            if kb_sources:
                assistant_blocks.append({"type": "kb_sources", "items": kb_sources})
            for img in result.final_images:
                # 前端 blockUrl 自动识别 data / url / path 三种源
                assistant_blocks.append({
                    "type": "image",
                    "mimeType": img.get("mimeType"),
                    "data": img.get("data"),
                    "url": img.get("url"),
                })
            # 模型调用失败：无论是否有部分产出，都追加常驻错误块并落库，
            # 避免前端刷新消息列表后错误提示「一闪而过」消失
            error_block: dict[str, Any] | None = None
            if result.finish_reason == "error":
                summary = (
                    f"模型调用失败（{used_params.provider} · "
                    f"{used_params.model}）"
                )
                detail = str(
                    _llm_failure_detail(result)
                    or (error_payload or {}).get("message")
                    or ""
                ).strip()
                hint = _llm_error_hint(detail)
                logger.error(
                    "run %s %s: %s",
                    state.run_id,
                    summary,
                    detail or "（无详细错误信息）",
                )
                error_block = {"type": "error", "text": summary, "detail": detail, "hint": hint}
                assistant_blocks.append(error_block)
            if assistant_blocks:
                db.add(
                    Message(
                        session_id=state.session_id,
                        role="assistant",
                        content_blocks=assistant_blocks,
                        duration_ms=duration_ms,
                        prompt_tokens=usage_totals["prompt_tokens"],
                        completion_tokens=usage_totals["completion_tokens"],
                        total_tokens=usage_totals["total_tokens"],
                    )
                )
                db.commit()
                persisted = True
            if error_block is not None:
                emit(
                    "error",
                    {
                        "message": error_block["text"],
                        "detail": error_block["detail"],
                        "hint": error_block["hint"],
                        "model": used_params.model,
                        "provider": used_params.provider,
                        "auto_routed": context.auto_routed,
                    },
                )
            end_payload: dict[str, Any] = {
                "finish_reason": result.finish_reason,
                "final_response": result.final_response,
                "reasoning": result.reasoning,
                "final_images": result.final_images,
                "duration_ms": duration_ms,
                "usage": dict(usage_totals),
            }
            if team_state is not None:
                end_payload["team"] = team_state
            emit("run/end", end_payload)
        except asyncio.CancelledError:
            # 硬取消：模型请求/工具阻塞期间也能立即结束，并把已生成内容落库与下发终态事件
            logger.info("run %s 已被用户停止", state.run_id)
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            partial_text, partial_reasoning = _interrupted_output(state.buffer)
            try:
                if not persisted:
                    interrupted_blocks: list[dict[str, Any]] = []
                    if partial_reasoning:
                        interrupted_blocks.append(
                            {"type": "reasoning", "text": partial_reasoning}
                        )
                    if partial_text:
                        interrupted_blocks.append({"type": "text", "text": partial_text})
                    if interrupted_blocks:
                        db.add(
                            Message(
                                session_id=state.session_id,
                                role="assistant",
                                content_blocks=interrupted_blocks,
                                duration_ms=duration_ms,
                                prompt_tokens=usage_totals["prompt_tokens"],
                                completion_tokens=usage_totals["completion_tokens"],
                                total_tokens=usage_totals["total_tokens"],
                            )
                        )
                        db.commit()
                        persisted = True
                emit(
                    "run/end",
                    {
                        "finish_reason": "interrupted",
                        "final_response": partial_text,
                        "reasoning": partial_reasoning,
                        "final_images": [],
                        "duration_ms": duration_ms,
                        "usage": dict(usage_totals),
                        "cancelled": True,
                    },
                )
            except Exception:  # noqa: BLE001 - 收尾失败不应掩盖取消信号
                logger.exception("run %s 取消收尾失败", state.run_id)
                db.rollback()
            raise
        except Exception as exc:
            # 未预期异常：同样把错误落库，保证刷新后用户仍能看到失败原因
            logger.exception("run %s 执行异常", state.run_id)
            detail = f"{type(exc).__name__}: {exc}"
            emit("error", {"message": "运行异常", "detail": detail})
            if not persisted:
                try:
                    db.add(
                        Message(
                            session_id=state.session_id,
                            role="assistant",
                            content_blocks=[
                                {"type": "error", "text": "运行异常", "detail": detail}
                            ],
                        )
                    )
                    db.commit()
                    persisted = True
                except Exception:  # noqa: BLE001 - 落库失败不应掩盖原始异常
                    db.rollback()
        finally:
            state.done = True
            if runtime is not None:
                try:
                    await runtime.close()
                except asyncio.CancelledError:
                    pass
                except Exception:  # noqa: BLE001 - 关闭失败不影响运行终态
                    logger.exception("run %s 关闭运行时失败", state.run_id)
            db.close()


# 全局单例
run_manager = RunManager()
