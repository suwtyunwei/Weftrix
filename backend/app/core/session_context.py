"""全局会话上下文复用。

统一为普通对话 / 单 Agent / 多 Agent 提供两件事：

1. **历史上下文**：从 Message 表还原最近若干轮对话，供本地运行时拼进
   messages（SDK 模式由 harness 自身延续会话，重复注入会失真，因此不强制使用）。
2. **任务结果复用**：把历史 MCP / 查询类工具的成功结果作为可复用产物，
   - 以提示词摘要形式注入，让模型知道「这份数据已经查过了」；
   - 以机制层缓存拦截完全相同的工具调用，避免重复请求 MCP。

约束：
- 所有数据按 ``session_id`` 隔离，查询不跨会话，保证多会话并发互不串扰；
- 有副作用的工具（写文件、执行命令、创建文档等）一律不参与复用；
- 用户明确要求「重新查询 / 最新数据」时关闭复用，正常走实时调用；
- 任何异常都降级为空上下文，绝不阻断对话主流程。
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

# 历史窗口：与原有 Chat 模式保持一致，避免突然放大上下文与 token 消耗
HISTORY_MESSAGES = 12
HISTORY_MAX_CHARS = 6000
# 单条历史消息的截断长度（工具长输出不进历史，只保留助手结论）
HISTORY_ITEM_CHARS = 1200
# 任务产物摘要：最多几条、单条与总量上限
ARTIFACT_LIMIT = 10
ARTIFACT_ITEM_CHARS = 800
ARTIFACT_MAX_CHARS = 4000

# 结构化任务上下文：只描述「本会话最近一次有效任务」，不进长期记忆。
# 读取最近 600 条工具轨迹，聚焦最近若干条工具调用，避免 prompt 无限膨胀。
TASK_TRACE_LIMIT = 600
TASK_TOOL_LIMIT = 16
TASK_ITEM_CHARS = 900
TASK_PROMPT_MAX_CHARS = 7000
# 最近几次用户输入的预览（run/start 事件）用于还原任务目标
TASK_GOAL_LOOKBACK = 3

# 明确要求获取最新 / 重新执行：命中则不做结果复用，保证数据新鲜度
_FRESH_PATTERNS = re.compile(
    r"(重新(?:查询|检索|执行|获取|拉取|生成|分析|统计|跑)|再(?:查|检索|执行|跑)一?次|"
    r"再次(?:查询|检索|执行)|最新|实时|刷新|更新一下|重新拉取|"
    r"re-?run|refresh|latest|real-?time|again\b)",
    re.IGNORECASE,
)

# 有副作用 / 非幂等的工具：即使参数完全相同也必须重新执行
_NO_REUSE_KEYWORDS = (
    "write",
    "delete",
    "mkdir",
    "create",
    "modify",
    "append",
    "move",
    "copy",
    "remove",
    "rename",
    "upload",
    "deploy",
    "restart",
    "apply",
    "patch",
    "send",
    "submit",
    "post",
    "exec",
    "run",
    "shell",
    "ssh",
    "ask_user",
)
# 插件工具可能带外部副作用，默认不复用；MCP / 内置查询工具可复用
_NO_REUSE_PREFIXES = ("plugin__",)


def wants_fresh_data(text: str) -> bool:
    """用户是否明确要求重新执行 / 获取最新数据（命中即关闭复用）。"""
    return bool(_FRESH_PATTERNS.search(text or ""))


def reusable_tool(tool: str) -> bool:
    """工具是否允许复用历史结果：查询类可复用，写 / 执行类一律重新调用。"""
    name = (tool or "").strip().lower()
    if not name:
        return False
    if name.startswith(_NO_REUSE_PREFIXES):
        return False
    return not any(keyword in name for keyword in _NO_REUSE_KEYWORDS)


# 数据时效：实时监控类结果超过 15 分钟、文件读取超过 10 分钟不再机制层复用，
# 避免用户换个说法后静默拿到过期指标或已变更的文件内容。
MONITORING_TTL_SECONDS = 15 * 60
DOC_TTL_SECONDS = 10 * 60
_MONITORING_TOOL_RE = re.compile(
    r"(prometheus|monitor|metric|grafana|zabbix|skywalking|loki|kubernetes|k8s|elasticsearch)",
    re.IGNORECASE,
)
_DOC_READ_TOOL_RE = re.compile(r"^(?:fs__read_file|office__read|kb_search|wiki)", re.IGNORECASE)


def _tool_ttl(tool: str) -> int | None:
    name = (tool or "").strip()
    if _MONITORING_TOOL_RE.search(name):
        return MONITORING_TTL_SECONDS
    if _DOC_READ_TOOL_RE.search(name):
        return DOC_TTL_SECONDS
    return None


def _is_expired_at(tool: str, created_at: datetime | None) -> bool:
    ttl = _tool_ttl(tool)
    if ttl is None or created_at is None:
        return False
    moment = created_at
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    try:
        age = (datetime.now(timezone.utc) - moment).total_seconds()
    except (TypeError, ValueError):
        return False
    return age > ttl


def _age_text(created_at: datetime | None) -> str:
    if created_at is None:
        return ""
    moment = created_at
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    try:
        minutes = int((datetime.now(timezone.utc) - moment).total_seconds() // 60)
    except (TypeError, ValueError):
        return ""
    if minutes <= 0:
        return "（刚刚采集）"
    return f"（约 {minutes} 分钟前采集）"


def _args_hash(args: Any) -> str:
    try:
        body = json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        body = str(args)
    return hashlib.sha1(body.encode("utf-8", "replace")).hexdigest()[:16]


# ------------------------------------------------------------------ 历史上下文
def _message_text(message: Any) -> str:
    """提取一条消息的正文：只取 text 块，跳过卡片 / 错误 / 提问等非正文块。"""
    blocks = getattr(message, "content_blocks", None) or []
    skip_types = {"mode_suggestion", "ask", "error", "reasoning", "web_sources", "kb_sources"}
    parts: list[str] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") in skip_types:
            continue
        text = str(block.get("text") or "").strip()
        if text:
            parts.append(text)
    return "\n".join(parts).strip()


def history_messages(
    db: Session,
    session_id: str,
    *,
    limit: int = HISTORY_MESSAGES,
    max_chars: int = HISTORY_MAX_CHARS,
    exclude_latest_user: bool = True,
) -> list[dict[str, str]]:
    """还原最近对话为 OpenAI messages；按会话隔离、最新在末尾。"""
    from ..models import Message

    try:
        rows = (
            db.query(Message)
            .filter(Message.session_id == session_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit * 3)
            .all()
        )
    except Exception:  # noqa: BLE001 - 历史读取失败不应阻断对话
        logger.exception("读取会话历史失败: %s", session_id)
        return []

    # 最新一条通常是本轮刚落库的用户消息，由 blocks 单独携带，避免重复
    if exclude_latest_user and rows and rows[0].role == "user":
        rows = rows[1:]

    picked: list[dict[str, str]] = []
    used = 0
    for row in rows:
        text = _message_text(row)
        if not text:
            continue
        text = text[:HISTORY_ITEM_CHARS]
        used += len(text)
        if used > max_chars:
            break
        picked.append({"role": "user" if row.role == "user" else "assistant", "content": text})
        if len(picked) >= limit:
            break
    return list(reversed(picked))


def history_prompt(messages: list[dict[str, str]]) -> str:
    """把历史消息拼成一段文本，供无法承载多轮 messages 的场景（SDK / 团队）使用。"""
    if not messages:
        return ""
    lines = []
    for item in messages:
        role = "用户" if item["role"] == "user" else "助手"
        lines.append(f"[{role}] {item['content']}")
    body = "\n".join(lines)
    if len(body) > HISTORY_MAX_CHARS:
        body = body[-HISTORY_MAX_CHARS:]
    return (
        "以下为此前对话（用于延续上下文，不要重复已完成的工作）：\n" + body
    )


# ------------------------------------------------------------------ 任务产物复用
@dataclass
class Artifact:
    tool: str
    args: Any
    result: str
    run_id: str = ""
    created_at: datetime | None = None

    def describe(self) -> str:
        try:
            args_text = json.dumps(self.args or {}, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            args_text = str(self.args)
        if len(args_text) > 200:
            args_text = f"{args_text[:200]}…"
        body = (self.result or "").strip()
        if len(body) > ARTIFACT_ITEM_CHARS:
            body = f"{body[:ARTIFACT_ITEM_CHARS]}…"
        return f"- 工具 `{self.tool}`，参数 {args_text}\n  结果摘要：{body}"


def recent_artifacts(db: Session, session_id: str, *, limit: int = ARTIFACT_LIMIT) -> list[Artifact]:
    """从轨迹事件还原最近的查询类工具成功结果（按会话隔离，最新优先）。"""
    from ..models import TraceEvent

    try:
        rows = (
            db.query(TraceEvent)
            .filter(
                TraceEvent.session_id == session_id,
                TraceEvent.event_type.in_(("tool/call", "tool/result", "agent/tool")),
            )
            .order_by(TraceEvent.created_at.desc(), TraceEvent.id.desc())
            .limit(400)
            .all()
        )
    except Exception:  # noqa: BLE001 - 轨迹读取失败不应阻断对话
        logger.exception("读取会话任务产物失败: %s", session_id)
        return []

    # 事件按倒序拿到：先记录每个 run 里出现过的结果，再用更早的 call 反查参数。
    # 多 Agent 成员的调用被包装成 agent/tool（phase=call|result），一并还原。
    artifacts: list[Artifact] = []
    seen: set[tuple[str, str]] = set()
    pending: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        payload = row.payload or {}
        tool = str(payload.get("tool") or "")
        if not tool:
            continue
        is_result = row.event_type == "tool/result" or (
            row.event_type == "agent/tool" and payload.get("phase") == "result"
        )
        is_call = row.event_type == "tool/call" or (
            row.event_type == "agent/tool" and payload.get("phase") == "call"
        )
        key = (row.run_id, tool)
        if is_result:
            if payload.get("is_error"):
                continue
            if not reusable_tool(tool):
                continue
            pending.setdefault(key, []).append(
                {"content": str(payload.get("content") or ""), "matched": False}
            )
        elif is_call:
            bucket = pending.get(key)
            if not bucket:
                continue
            for slot in bucket:
                if not slot["matched"]:
                    slot["matched"] = True
                    args = payload.get("arguments")
                    digest = (tool, _args_hash(args))
                    if digest in seen:
                        break
                    seen.add(digest)
                    artifacts.append(
                        Artifact(
                            tool=tool,
                            args=args,
                            result=slot["content"],
                            run_id=row.run_id,
                            created_at=row.created_at,
                        )
                    )
                    break
        if len(artifacts) >= limit:
            break
    return artifacts


def artifacts_prompt(artifacts: list[Artifact]) -> str:
    """任务产物提示词：明确要求优先复用，避免重复调用 MCP。"""
    if not artifacts:
        return ""
    body = "\n".join(item.describe() for item in artifacts)
    if len(body) > ARTIFACT_MAX_CHARS:
        body = f"{body[:ARTIFACT_MAX_CHARS]}…"
    return (
        "\n\n【可复用的历史任务结果】本会话此前已完成以下查询 / 任务，结果如下：\n"
        f"{body}\n"
        "复用要求：\n"
        "1. 用户基于上述结果做总结、分析、改写、格式转换或生成 Word/PDF 时，直接复用已有结果，"
        "不要再次调用相同工具或重复检索。\n"
        "2. 仅当用户明确要求重新查询 / 获取最新数据，或已有结果不足以完成任务时，才重新调用工具。\n"
        "3. 引用历史结果时说明其来源（工具名 + 参数），不要编造未出现的数据。"
    )


# ------------------------------------------------------------------ 结构化任务上下文
# 与长期记忆严格分离：这里只描述「本会话最近一次有效任务」的短期执行状态，
# 由 TraceEvent / Message 还原，不写入 MemoryItem，也不跨会话共享。
_TIME_RANGE_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:s|m|min|h|hr|d|day|w)\b", re.IGNORECASE)
_TIME_KEY_RE = re.compile(
    r"(range|duration|start|end|time|since|until|from|to|window|step|interval|period)",
    re.IGNORECASE,
)
_METRIC_KEY_RE = re.compile(r"(metric|expr|query|promql|measurement|field)", re.IGNORECASE)
_FILTER_KEY_RE = re.compile(
    r"(instance|node|host|job|namespace|pod|device|mount|cluster|service|label|filter|selector)",
    re.IGNORECASE,
)
_METRIC_WORD_RE = re.compile(
    r"\b(cpu|memory|mem|disk|io|network|net|load|gpu|latency|qps)\b", re.IGNORECASE
)
_DOC_TOOL_RE = re.compile(r"(read|file|doc|kb|knowledge|rag|wiki|pdf|office|search)", re.IGNORECASE)

# 意图识别：延续 / 修改 / 补充 / 纠正 / 新任务
_CONTINUE_RE = re.compile(
    r"(继续|接着|然后|下一步|再按|再次|基于(?:上面|刚才|之前|上轮)|在此基础上|沿用|还是|同样|"
    r"这份|这个报告|该报告|刚才|上面|之前|前面|上次)",
)
_CORRECT_RE = re.compile(r"(不对|不是|错了|有误|纠正|更正|你理解错|应该(?:是|按)|重新说|说错)")
_SUPPLEMENT_RE = re.compile(
    r"(增加|补充|添加|再加|还要|顺便|同时(?:按|从)|扩展|扩写|细化|深入分析)"
)
_MODIFY_RE = re.compile(
    r"(改成|改为|换成|调整为|修改|删除|去掉|精简|压缩|展开|分组|排序|格式|"
    r"按.{0,8}(?:维度|方式|角度|方向)|从.{1,10}开始)"
)
_NEW_TASK_RE = re.compile(
    r"(新任务|新的任务|全新的|另一个(?:问题|任务|话题)|换(?:个|一个)话题|无关|"
    r"重新开始|从头开始|忘掉(?:上面|之前))"
)
# 「从 X 开始 / 按 X 维度」这类表达只有在缺少具体对象时才需要澄清
_AMBIGUOUS_RE = re.compile(r"(从.{1,10}开始|按.{1,10}(?:维度|方式|角度|方向))")
_CONCRETE_RE = re.compile(
    r"(逐|每个|所有|全部|指定|具体|node[-\s_]?\d|节点\s*[A-Za-z0-9_.-]+|按节点列表|列表)"
)

_INTENT_LABELS = {
    "continue": "延续上一轮任务",
    "modify": "修改上一轮任务",
    "supplement": "补充上一轮任务",
    "correct": "纠正上一轮结果",
    "new_task": "全新任务",
    "unknown": "未识别",
}
_STATUS_LABELS = {
    "completed": "上一轮已完成",
    "partial": "上一轮部分步骤失败",
    "failed": "上一轮执行失败",
    "unknown": "上一轮状态未知",
    "none": "暂无任务",
}


@dataclass
class TaskStep:
    """一次工具调用及其结果（成功后可用于复用，失败后用于判断重试策略）。"""

    tool: str
    args: Any = None
    result: str = ""
    is_error: bool = False
    run_id: str = ""
    created_at: datetime | None = None


@dataclass
class TaskState:
    """本会话最近一次有效任务的执行快照（短期状态，不进长期记忆）。"""

    goal: str = ""
    last_user_text: str = ""
    steps: list[TaskStep] = field(default_factory=list)
    failures: list[TaskStep] = field(default_factory=list)
    docs: list[str] = field(default_factory=list)
    conditions: dict[str, str] = field(default_factory=dict)
    status: str = "none"
    run_id: str = ""

    @property
    def has_task(self) -> bool:
        return bool(self.goal or self.steps or self.failures)


def _cap(text: str, limit: int = 200) -> str:
    body = (text or "").strip()
    return body if len(body) <= limit else f"{body[:limit]}…"


def _string_items(args: Any) -> list[tuple[str, str]]:
    """把工具参数摊平成 (key, text) 列表，供条件提取与文档识别。"""
    items: list[tuple[str, str]] = []
    if isinstance(args, dict):
        for key, value in args.items():
            if isinstance(value, (dict, list)):
                text = json.dumps(value, ensure_ascii=False, sort_keys=True)
            else:
                text = str(value)
            if text.strip():
                items.append((str(key), text.strip()))
    elif args is not None:
        text = str(args).strip()
        if text:
            items.append(("", text))
    return items


def _args_preview(args: Any, limit: int = 240) -> str:
    try:
        body = json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        body = str(args)
    return _cap(body, limit)


def extract_conditions(args: Any) -> dict[str, str]:
    """从工具参数提取查询条件（时间范围 / 指标 / 筛选），供下一轮继承。"""
    time_parts: list[str] = []
    metric_parts: list[str] = []
    filter_parts: list[str] = []
    for key, text in _string_items(args):
        if _TIME_KEY_RE.search(key):
            time_parts.append(f"{key}={text}")
        elif _METRIC_KEY_RE.search(key):
            metric_parts.append(f"{key}={text}")
        elif _FILTER_KEY_RE.search(key):
            filter_parts.append(f"{key}={text}")
        else:
            match = _TIME_RANGE_RE.search(text)
            if match:
                time_parts.append(match.group(0))
        if not _METRIC_KEY_RE.search(key):
            metric_parts.extend(word.lower() for word in _METRIC_WORD_RE.findall(text))
    conditions: dict[str, str] = {}
    if time_parts:
        conditions["时间范围"] = _cap("; ".join(dict.fromkeys(time_parts)))
    if metric_parts:
        conditions["指标"] = _cap("; ".join(dict.fromkeys(metric_parts)))
    if filter_parts:
        conditions["筛选条件"] = _cap("; ".join(dict.fromkeys(filter_parts)))
    return conditions


def _is_call_event(event_type: str, payload: dict[str, Any]) -> bool:
    return event_type == "tool/call" or (
        event_type == "agent/tool" and payload.get("phase") == "call"
    )


def _is_result_event(event_type: str, payload: dict[str, Any]) -> bool:
    return event_type == "tool/result" or (
        event_type == "agent/tool" and payload.get("phase") == "result"
    )


def _task_steps(db: Session, session_id: str) -> tuple[list[TaskStep], list[TaskStep], str]:
    """还原最近一次含工具事件的运行：成功步骤 + 失败步骤 + run_id。"""
    from ..models import TraceEvent

    try:
        rows = (
            db.query(TraceEvent)
            .filter(
                TraceEvent.session_id == session_id,
                TraceEvent.event_type.in_(("tool/call", "tool/result", "agent/tool")),
            )
            .order_by(TraceEvent.created_at.desc(), TraceEvent.id.desc())
            .limit(TASK_TRACE_LIMIT)
            .all()
        )
    except Exception:  # noqa: BLE001 - 任务上下文读取失败不能阻断对话
        logger.exception("读取结构化任务轨迹失败: %s", session_id)
        return [], [], ""
    if not rows:
        return [], [], ""

    run_id = rows[0].run_id or ""
    run_rows = [row for row in rows if (row.run_id or "") == run_id]
    run_rows.reverse()  # 正序：call 在前，result 在后
    pending: dict[str, list[Any]] = {}
    steps: list[TaskStep] = []
    failures: list[TaskStep] = []
    for row in run_rows:
        payload = row.payload or {}
        tool = str(payload.get("tool") or "")
        # ask_user 是交互动作，不属于任务数据证据
        if not tool or tool == "ask_user":
            continue
        if _is_call_event(row.event_type, payload):
            pending.setdefault(tool, []).append(payload.get("arguments"))
        elif _is_result_event(row.event_type, payload):
            queue = pending.get(tool) or []
            args = queue.pop(0) if queue else None
            step = TaskStep(
                tool=tool,
                args=args,
                result=str(payload.get("content") or ""),
                is_error=bool(payload.get("is_error")),
                run_id=run_id,
                created_at=row.created_at,
            )
            if step.is_error:
                failures.append(step)
            elif reusable_tool(tool):
                steps.append(step)
    return steps[:TASK_TOOL_LIMIT], failures[:TASK_TOOL_LIMIT], run_id


def _recent_inputs(db: Session, session_id: str, limit: int = TASK_GOAL_LOOKBACK) -> list[str]:
    """最近几次 run/start 的输入预览（旧→新），用于还原任务目标。"""
    from ..models import TraceEvent

    try:
        rows = (
            db.query(TraceEvent)
            .filter(
                TraceEvent.session_id == session_id,
                TraceEvent.event_type == "run/start",
            )
            .order_by(TraceEvent.created_at.desc(), TraceEvent.id.desc())
            .limit(limit)
            .all()
        )
    except Exception:  # noqa: BLE001
        return []
    texts: list[str] = []
    for row in rows:
        text = _cap(str((row.payload or {}).get("input_preview") or ""), 400)
        if text:
            texts.append(text)
    return list(reversed(texts))


def build_task_state(db: Session, session_id: str) -> TaskState | None:
    """组装本会话最近一次有效任务的结构化快照；没有历史任务时返回 None。"""
    steps, failures, run_id = _task_steps(db, session_id)
    goals = _recent_inputs(db, session_id)
    if not steps and not failures and not goals:
        return None

    conditions: dict[str, str] = {}
    for step in steps:
        conditions.update(extract_conditions(step.args))

    docs: list[str] = []
    for step in steps:
        if step.is_error or not _DOC_TOOL_RE.search(step.tool):
            continue
        label = ""
        for key, value in _string_items(step.args):
            if re.search(r"(path|file|name|title|url|doc|dataset|query)", key, re.IGNORECASE):
                label = value
                break
        if not label:
            items = _string_items(step.args)
            label = items[0][1] if items else ""
        entry = f"{step.tool}: {_cap(label, 120)}"
        if entry not in docs:
            docs.append(entry)

    if failures and not steps:
        status = "failed"
    elif failures:
        status = "partial"
    elif steps:
        status = "completed"
    else:
        status = "unknown"

    return TaskState(
        goal=goals[0] if goals else "",
        last_user_text=goals[-1] if goals else "",
        steps=steps,
        failures=failures,
        docs=docs,
        conditions=conditions,
        status=status,
        run_id=run_id,
    )


def _ambiguous_request(text: str) -> bool:
    return bool(_AMBIGUOUS_RE.search(text or "")) and not bool(_CONCRETE_RE.search(text or ""))


def classify_followup(text: str, has_task: bool = True) -> tuple[str, bool]:
    """判定本轮请求与上一轮任务的关系，返回 (意图, 是否需要先澄清)。

    纯规则、确定性、可在测试中断言；不额外消耗模型调用。
    """
    body = (text or "").strip()
    if not has_task:
        return "new_task", False
    if _NEW_TASK_RE.search(body):
        return "new_task", False
    if _CORRECT_RE.search(body):
        return "correct", _ambiguous_request(body)
    if _SUPPLEMENT_RE.search(body):
        return "supplement", _ambiguous_request(body)
    if _MODIFY_RE.search(body):
        return "modify", _ambiguous_request(body)
    if _CONTINUE_RE.search(body):
        return "continue", False
    # 有历史任务、但用户没有明显的换任务标记时，按延续处理（最常见）
    return "continue", False


def task_state_prompt(
    state: TaskState | None,
    intent: str = "unknown",
    *,
    clarify: bool = False,
    allow_reuse: bool = True,
) -> str:
    """把结构化任务状态渲染成运行时提示词；新任务 / 无任务时返回空串。"""
    if state is None or intent == "new_task":
        return ""

    lines: list[str] = [
        "【本会话任务上下文（平台结构化快照，仅本会话短期使用，不属于长期记忆）】"
    ]
    if state.goal:
        lines.append(f"- 任务目标：{_cap(state.goal, 300)}")
    if state.last_user_text and state.last_user_text != state.goal:
        lines.append(f"- 最近一次用户请求：{_cap(state.last_user_text, 300)}")
    if state.conditions:
        cond = "；".join(f"{key}={value}" for key, value in state.conditions.items())
        lines.append(f"- 已确认查询条件：{_cap(cond, 400)}")
    lines.append(f"- 任务状态：{_STATUS_LABELS.get(state.status, state.status)}")

    if state.steps:
        lines.append(f"- 已成功执行且仍有效的工具调用（{len(state.steps)} 条，可直接复用）：")
        for index, step in enumerate(state.steps, 1):
            lines.append(
                f"  {index}. `{step.tool}` 参数 {_args_preview(step.args)}"
                f"{_age_text(step.created_at)}；"
                f"结果摘要：{_cap(step.result, TASK_ITEM_CHARS)}"
            )
    if state.failures:
        lines.append("- 上一轮失败的步骤（不要原样重试，先判断失败原因）：")
        for index, step in enumerate(state.failures, 1):
            lines.append(
                f"  {index}. `{step.tool}` 参数 {_args_preview(step.args)}；"
                f"错误：{_cap(step.result, 300)}"
            )
    if state.docs:
        lines.append("- 已读取的文档 / 资料：" + "；".join(state.docs[:8]))

    lines.append("")
    lines.append(f"【本轮意图判定：{_INTENT_LABELS.get(intent, intent)}】")
    if intent == "continue":
        lines.append(
            "用户是在延续上一轮任务：直接基于上面的结果继续完成，不要重新规划整个任务，"
            "也不要重新读取与当前目标无关的文档。"
        )
    elif intent == "modify":
        lines.append(
            "用户只修改上一轮任务的某一部分：其余目标、时间范围、指标与筛选条件必须保持不变；"
            "优先调整输出结构或复用已有数据，只有确实缺少新数据时才调用工具。"
        )
    elif intent == "supplement":
        lines.append(
            "用户要在原任务上补充新的分析维度：保留原查询条件，先复用已有结果；"
            "只有新增维度确实需要新数据时，才发起新的工具调用。"
        )
    elif intent == "correct":
        lines.append(
            "用户在纠正上一轮结果：先明确被纠正的点，基于已有证据修正结论；"
            "不要为了重新回答而重复执行已经成功的工具。"
        )

    if clarify:
        lines.append(
            "【必须先澄清】本轮要求存在歧义（例如「从节点开始」可能是逐节点展开，"
            "也可能是从某个指定节点开始）。必须先调用 ask_user 工具向用户澄清具体含义，"
            "得到回答后再执行；禁止自行猜测后读取一批无关数据。"
        )

    lines.append("【复用规则】")
    if allow_reuse:
        lines.append(
            "1. 相同工具、相同参数且已成功返回的查询不要重复调用；直接引用上面的结果并说明来源。"
        )
    else:
        lines.append(
            "1. 本轮用户明确要求最新 / 实时数据：不得复用历史结果，必须重新调用工具获取。"
        )
    lines.append(
        "2. 历史文档与实时监控数据必须明确区分：不能用文档内容替代实时指标，也不能用监控数据冒充文档结论。"
    )
    lines.append("3. 与本轮目标无关的历史结果不要读取、不要引用；历史结果不足以完成任务时才补充查询。")

    return "\n".join(lines)[:TASK_PROMPT_MAX_CHARS]


# ------------------------------------------------------------------ 机制层缓存
# 进程内缓存：同一会话内完全相同的查询只真正执行一次（重启后由轨迹事件兜底）
_tool_cache: dict[str, dict[tuple[str, str], str]] = {}
_tool_cache_ts: dict[str, dict[tuple[str, str], float]] = {}


def record_tool_result(session_id: str, tool: str, args: Any, result: str) -> None:
    """记录一次成功的查询类工具结果，供后续相同调用复用。"""
    if not session_id or not reusable_tool(tool) or not (result or "").strip():
        return
    key = (tool, _args_hash(args))
    _tool_cache.setdefault(session_id, {})[key] = result
    _tool_cache_ts.setdefault(session_id, {})[key] = time.monotonic()


def lookup_tool_result(
    session_id: str, tool: str, args: Any, session_factory: Any = None
) -> str | None:
    """查找可复用的历史结果：先内存缓存，再回退到轨迹事件。"""
    if not session_id or not reusable_tool(tool):
        return None
    key = (tool, _args_hash(args))
    cached = _tool_cache.get(session_id, {}).get(key)
    if cached is not None:
        recorded = _tool_cache_ts.get(session_id, {}).get(key)
        ttl = _tool_ttl(tool)
        if ttl is None or recorded is None or (time.monotonic() - recorded) <= ttl:
            return cached
        # 超过时效：丢弃内存缓存，避免继续复用过期监控数据
        _tool_cache.get(session_id, {}).pop(key, None)
        _tool_cache_ts.get(session_id, {}).pop(key, None)
    # 进程重启后内存缓存为空：用轨迹事件还原一次并回填
    factory = session_factory or _session_factory
    if factory is None:
        return None
    try:
        with factory() as db:
            for artifact in recent_artifacts(db, session_id, limit=ARTIFACT_LIMIT * 2):
                if artifact.tool != tool:
                    continue
                if _args_hash(artifact.args) != _args_hash(args):
                    continue
                if _is_expired_at(artifact.tool, artifact.created_at):
                    return None
                _tool_cache.setdefault(session_id, {})[key] = artifact.result
                _tool_cache_ts.setdefault(session_id, {})[key] = time.monotonic()
                return artifact.result
    except Exception:  # noqa: BLE001 - 缓存回填失败按未命中处理
        logger.exception("回填工具结果缓存失败: %s", session_id)
    return None


def clear_session_cache(session_id: str) -> None:
    """清除某会话的进程内工具结果缓存（删除会话 / 显式重新查询时调用）。"""
    _tool_cache.pop(session_id, None)
    _tool_cache_ts.pop(session_id, None)


# 由调用方在缺少 session_factory 时回退使用的默认工厂（通常为 None）
_session_factory: Any = None


# ------------------------------------------------------------------ 聚合入口
@dataclass
class ReuseContext:
    """一次运行可用的上下文复用数据。"""

    history: list[dict[str, str]] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    allow_reuse: bool = True
    task: TaskState | None = None
    intent: str = "unknown"
    needs_clarify: bool = False

    @property
    def history_text(self) -> str:
        return history_prompt(self.history)

    @property
    def artifacts_text(self) -> str:
        return artifacts_prompt(self.artifacts) if self.allow_reuse else ""

    @property
    def task_text(self) -> str:
        """结构化任务状态提示词（新任务 / 无任务时为空）。"""
        return task_state_prompt(
            self.task,
            self.intent,
            clarify=self.needs_clarify,
            allow_reuse=self.allow_reuse,
        )

    @property
    def prompt(self) -> str:
        """SDK / 团队场景使用的合并提示词（历史 + 结构化任务状态）。"""
        return f"{self.history_text}{self.task_text}".strip()


def build_reuse_context(db: Session, session_id: str, user_text: str) -> ReuseContext:
    """构建历史 + 结构化任务上下文；失败时返回空对象，不影响主流程。"""
    try:
        history = history_messages(db, session_id)
        allow = not wants_fresh_data(user_text)
        artifacts = recent_artifacts(db, session_id) if allow else []
        task = build_task_state(db, session_id)
        has_task = bool(task and task.has_task)
        intent, clarify = classify_followup(user_text, has_task)
        # 用户明确发起全新任务时，不继承上一轮任务数据，也无需澄清旧任务；
        # 同时关闭机制层复用，避免新任务命中旧任务的同名工具结果。
        if intent == "new_task":
            clarify = False
            allow = False
            artifacts = []
        return ReuseContext(
            history=history,
            artifacts=artifacts,
            allow_reuse=allow,
            task=task,
            intent=intent,
            needs_clarify=clarify,
        )
    except Exception:  # noqa: BLE001 - 增强能力失败必须降级
        logger.exception("构建上下文复用数据失败: %s", session_id)
        return ReuseContext()
