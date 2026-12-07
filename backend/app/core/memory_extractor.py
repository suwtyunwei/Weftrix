"""异步记忆提取：规则 + LLM 辅助分类、评估、去重与冲突审核。

任务通过 memory_extraction_jobs 持久化，进程重启后 recover_pending_jobs()
会重新投递 pending/failed 任务；job_key 唯一保证同一消息不会重复提取。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import MemoryExtractionJob, MemoryItem, ModelConfig
from . import embedding as embedding_client
from . import memory_service

logger = logging.getLogger(__name__)

LLM_TIMEOUT = 60.0
MAX_LLM_MEMORIES = 5
NEGATIONS = ("不", "别", "禁止", "不要", "不能", "无需", "避免", "讨厌", "不喜欢")

_EXTRACT_PROMPT = """你是企业 AIOps 平台的长期记忆提取器。请从下面的用户消息中提取**值得长期保存**的记忆。

只保留稳定、可复用、对后续对话有价值的信息；不要保存寒暄、一次性请求、临时参数、密码/密钥/令牌等敏感信息。
最多输出 {max_items} 条，没有合适内容时输出空数组。

四类记忆定义：
- user：用户偏好、工作习惯、技术环境、长期要求（如“我负责支付系统”“默认用 Python”）
- episodic：历史任务、故障排查过程、问题原因与解决方案、重要决策
- semantic：稳定事实、业务知识、技术信息、系统架构
- procedural：经过验证的操作经验、可复用的执行流程/步骤

对每条记忆给出：
- content：精简后的中文陈述（不超过 200 字）
- type：user | episodic | semantic | procedural
- category：preference | fact | instruction（兼容旧分类）
- importance：0~1，长期价值越高越大
- confidence：0~1，用户明确表达=0.9；模型推断=0.6 以下
- explicit：true 表示用户明确说出，false 表示推断
- conflict：true 表示与既有常识/上下文明显矛盾，需要人工审核
- conflict_reason：冲突原因（无冲突为空）

只输出 JSON，不要 Markdown 代码块：
{{"memories":[{{"content":"...","type":"semantic","category":"fact","importance":0.7,"confidence":0.9,"explicit":true,"conflict":false,"conflict_reason":""}}]}}

用户消息：
{text}
"""


def _job_key(user_id: str, session_id: str | None, message_id: str | None, text: str) -> str:
    raw = f"{user_id}|{session_id or ''}|{message_id or ''}|{memory_service.content_hash(text)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


_QUESTION_RE = re.compile(
    r"[?？]"
    r"|^(?:请问|请帮我|帮我|我想知道|什么是|为什么|怎么|如何|是否|能否|能不能|可以|你好|您好|hi|hello)",
    re.IGNORECASE,
)


def should_extract(text: str) -> bool:
    """判断一条用户消息是否值得投递异步提取。

    纯提问 / 寒暄在规则层没有可提取内容，也没有长期保存价值，直接跳过；
    其余消息仍交给 rules + LLM 混合提取，避免漏掉规则未覆盖的事实。
    """
    raw = (text or "").strip()
    if len(raw) < 4:
        return False
    if memory_service.extract_candidates(raw):
        return True
    return not _QUESTION_RE.search(raw)


def queue_extraction(
    db: Session,
    *,
    user_id: str,
    text: str,
    session_id: str | None = None,
    run_id: str | None = None,
    message_id: str | None = None,
    model_config_id: str = "",
    agent_id: str | None = None,
    team_id: str | None = None,
) -> MemoryExtractionJob | None:
    """创建并投递异步提取任务；不阻塞当前请求。

    只接受真实用户主体；公开智能体（published:*）与无归属任务直接跳过，
    避免外部访客输入被写入共享的长期记忆。
    """
    if not memory_service.is_memory_principal(user_id) or not (text or "").strip():
        return None
    if not should_extract(text):
        return None
    policy = memory_service.effective_settings(db, user_id)
    if not policy["enabled"] or not policy["auto_capture"]:
        return None

    key = _job_key(user_id, session_id, message_id, text)
    exists = db.query(MemoryExtractionJob).filter(MemoryExtractionJob.job_key == key).first()
    if exists is not None:
        return exists

    job = MemoryExtractionJob(
        job_key=key,
        user_id=user_id,
        session_id=session_id,
        run_id=run_id,
        message_id=message_id,
        text=text[:4000],
        model_config_id=model_config_id or "",
        agent_id=agent_id,
        team_id=team_id,
        status="pending",
    )
    db.add(job)
    try:
        db.commit()
    except Exception:  # noqa: BLE001 - 并发重复投递时回退查已有任务
        db.rollback()
        return db.query(MemoryExtractionJob).filter(MemoryExtractionJob.job_key == key).first()
    db.refresh(job)
    _schedule(job.id)
    return job


def _schedule(job_id: str) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is not None:
        loop.create_task(process_job(job_id))
        return
    import threading

    threading.Thread(target=lambda: asyncio.run(process_job(job_id)), daemon=True).start()


async def process_job(job_id: str) -> None:
    """执行单个提取任务；失败时保留可重试状态，绝不向上抛异常。"""
    with SessionLocal() as db:
        job = db.get(MemoryExtractionJob, job_id)
        if job is None or job.status in ("done", "running"):
            return
        job.status = "running"
        job.attempts = int(job.attempts or 0) + 1
        job.updated_at = datetime.now(timezone.utc)
        db.commit()
        try:
            await _extract_for_job(db, job)
            job.status = "done"
            job.error = ""
        except Exception as exc:  # noqa: BLE001 - 任务失败不能影响对话
            logger.exception("[memory] 异步提取失败 job=%s", job.id)
            job.error = f"{type(exc).__name__}: {str(exc)[:400]}"
            job.status = "pending" if job.attempts < 3 else "failed"
        finally:
            job.updated_at = datetime.now(timezone.utc)
            db.commit()


async def _extract_for_job(db: Session, job: MemoryExtractionJob) -> None:
    policy = memory_service.effective_settings(db, job.user_id)
    if not policy["enabled"] or not policy["auto_capture"]:
        return

    candidates = memory_service.extract_candidates(job.text)
    if policy["auto_extract_mode"] == "hybrid":
        try:
            llm_rows = await _extract_with_llm(db, job, policy)
            candidates = _merge_candidates(candidates, llm_rows)
        except Exception as exc:  # noqa: BLE001 - LLM 失败保留规则提取
            logger.warning("[memory] LLM 提取失败，回退规则提取: %s", exc)

    candidates = candidates[: max(1, MAX_LLM_MEMORIES + 3)]
    if not candidates:
        return

    embeddings: list[list[float]] = []
    embedding_model = ""
    if policy["retrieval_mode"] in ("hybrid", "embedding"):
        try:
            model = embedding_client.resolve_model(db, policy["embedding_model_id"] or None)
            if model is not None:
                embedding_model = str(getattr(model, "model", "") or "")
                embeddings = await asyncio.to_thread(
                    embedding_client.embed_texts,
                    model,
                    [row["content"] for row in candidates],
                    30.0,
                )
        except Exception as exc:  # noqa: BLE001 - 向量失败降级关键词
            logger.warning("[memory] 提取阶段向量化失败: %s", exc)

    for index, cand in enumerate(candidates):
        content = (cand.get("content") or "").strip()
        if len(content) < 3:
            continue
        confidence = float(cand.get("confidence", 0.7))
        conflict_item = _detect_conflict(db, job.user_id, content, cand.get("category", "fact"))
        conflict = bool(cand.get("conflict")) or conflict_item is not None
        status = _review_status(policy, confidence, conflict)
        item, action = memory_service.upsert_memory(
            db,
            user_id=job.user_id,
            content=content,
            memory_type=str(cand.get("type") or cand.get("memory_type") or "semantic"),
            category=str(cand.get("category") or "fact"),
            source="auto",
            session_id=job.session_id,
            agent_id=job.agent_id,
            team_id=job.team_id,
            scope=_resolve_scope(cand, policy, job.agent_id, job.team_id),
            importance=float(cand.get("importance", 0.5)),
            confidence=confidence,
            explicit=bool(cand.get("explicit", False)),
            source_ref=job.run_id or job.message_id or job.id,
            embedding=embeddings[index] if index < len(embeddings) else None,
            embedding_model=embedding_model,
            status=status,
            review_note=str(cand.get("conflict_reason") or ("检测到与既有记忆冲突" if conflict_item else "")),
            conflict_with=conflict_item.id if conflict_item else None,
            lifecycle_days=int(policy["lifecycle_days"] or 0),
        )
        if item is not None and action in ("created", "conflict"):
            logger.info(
                "[memory] 记录 %s 类型=%s 状态=%s 用户=%s",
                action,
                item.memory_type,
                item.status,
                job.user_id,
            )


def _review_status(policy: dict[str, Any], confidence: float, conflict: bool) -> str:
    if conflict:
        return "pending"
    if policy["review_policy"] == "all":
        return "pending"
    if policy["review_policy"] == "low_confidence" and confidence < float(policy["review_threshold"]):
        return "pending"
    return "active"


def _resolve_scope(
    cand: dict[str, Any],
    policy: dict[str, Any],
    agent_id: str | None,
    team_id: str | None,
) -> str:
    """作用域收敛：只有本次运行真实具备的上下文才允许写入对应作用域。

    旧实现把团队作用域硬编码为 "default" 但不落 team_id，导致 team 记忆
    成为永远检索不到的孤儿数据；这里以任务实际携带的 team_id 为准。
    """
    requested = str(cand.get("scope") or "user")
    allowed = memory_service.allowed_scopes(policy["permission_scope"], agent_id, team_id)
    if requested in allowed:
        return requested
    return "user"


def _merge_candidates(rule_rows: list[dict[str, Any]], llm_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """规则与 LLM 结果合并：同内容优先保留 LLM 的分类/评分。"""
    merged: dict[str, dict[str, Any]] = {}
    for row in rule_rows:
        merged[memory_service.normalize_text(row["content"])] = row
    for row in llm_rows:
        content = (row.get("content") or "").strip()
        if len(content) < 3:
            continue
        key = memory_service.normalize_text(content)
        base = merged.get(key) or {}
        merged[key] = {
            "content": memory_service.trim_text(content),
            "category": row.get("category") if row.get("category") in memory_service.CATEGORIES else base.get("category", "fact"),
            "memory_type": row.get("type") if row.get("type") in memory_service.MEMORY_TYPES else base.get("memory_type", "semantic"),
            "importance": _clamp(row.get("importance"), base.get("importance", 0.5)),
            "confidence": _clamp(row.get("confidence"), base.get("confidence", 0.7)),
            "explicit": bool(row.get("explicit", base.get("explicit", False))),
            "conflict": bool(row.get("conflict")),
            "conflict_reason": str(row.get("conflict_reason") or ""),
            "scope": row.get("scope") if row.get("scope") in memory_service.SCOPES else "user",
        }
    return list(merged.values())


def _clamp(value: Any, default: float) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return float(default)


def _detect_conflict(db: Session, user_id: str, content: str, category: str) -> MemoryItem | None:
    """轻量规则冲突检测：同一主题下肯定/否定表述同时存在时进入审核。"""
    tokens = _tokens(content)
    if not tokens:
        return None
    has_neg = any(word in content for word in NEGATIONS)
    rows = (
        db.query(MemoryItem)
        .filter(
            MemoryItem.user_id == user_id,
            MemoryItem.status == "active",
            MemoryItem.category == category,
        )
        .limit(200)
        .all()
    )
    for row in rows:
        other_tokens = _tokens(row.content)
        if not other_tokens:
            continue
        overlap = len(tokens & other_tokens) / max(1, len(tokens | other_tokens))
        other_neg = any(word in row.content for word in NEGATIONS)
        if overlap >= 0.5 and has_neg != other_neg:
            return row
    return None


def _tokens(text: str) -> set[str]:
    from .memory_retrieval import tokenize

    return tokenize(text)


async def _call_llm(db: Session, job: MemoryExtractionJob, policy: dict[str, Any]) -> str:
    model_id = policy.get("extraction_model_id") or job.model_config_id
    cfg = db.get(ModelConfig, model_id) if model_id else None
    if cfg is None:
        cfg = db.query(ModelConfig).filter(ModelConfig.is_active.is_(True)).first()
    if cfg is None:
        raise RuntimeError("未配置可用于记忆提取的模型")
    base_url = (getattr(cfg, "base_url", "") or "").rstrip("/")
    api_key = getattr(cfg, "api_key", "") or ""
    if not base_url or not api_key:
        raise RuntimeError("记忆提取模型缺少 base_url 或 api_key")
    payload = {
        "model": getattr(cfg, "model", ""),
        "messages": [
            {
                "role": "user",
                "content": _EXTRACT_PROMPT.format(max_items=MAX_LLM_MEMORIES, text=job.text[:4000]),
            }
        ],
        "temperature": 0.1,
        "max_tokens": 1200,
        "stream": False,
    }
    headers = {"Authorization": f"Bearer {api_key}"}
    async with httpx.AsyncClient(timeout=LLM_TIMEOUT) as client:
        resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
    if resp.status_code >= 400:
        raise RuntimeError(f"记忆提取模型返回 HTTP {resp.status_code}")
    message = (resp.json().get("choices") or [{}])[0].get("message") or {}
    return (
        message.get("content")
        or message.get("reasoning_content")
        or message.get("reasoning")
        or ""
    )


async def _extract_with_llm(
    db: Session, job: MemoryExtractionJob, policy: dict[str, Any]
) -> list[dict[str, Any]]:
    raw = await _call_llm(db, job, policy)
    data = _parse_json(raw)
    rows = data.get("memories") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in rows[:MAX_LLM_MEMORIES]:
        if not isinstance(row, dict):
            continue
        content = str(row.get("content") or "").strip()
        if len(content) < 3:
            continue
        out.append(
            {
                "content": content,
                "type": row.get("type"),
                "category": row.get("category"),
                "importance": row.get("importance"),
                "confidence": row.get("confidence"),
                "explicit": row.get("explicit"),
                "conflict": row.get("conflict"),
                "conflict_reason": row.get("conflict_reason"),
                "scope": row.get("scope"),
            }
        )
    return out


def _parse_json(raw: str) -> Any:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        return json.loads(text[start : end + 1])
    except ValueError:
        return {}


def recover_pending_jobs() -> int:
    """进程启动时恢复未完成任务（pending 或失败重试次数未满）。"""
    with SessionLocal() as db:
        rows = (
            db.query(MemoryExtractionJob)
            .filter(
                MemoryExtractionJob.status.in_(("pending", "failed")),
                MemoryExtractionJob.attempts < 3,
            )
            .order_by(MemoryExtractionJob.created_at.asc())
            .limit(50)
            .all()
        )
        ids = [row.id for row in rows]
        for row in rows:
            if row.status == "failed":
                row.status = "pending"
        db.commit()
    for job_id in ids:
        _schedule(job_id)
    return len(ids)


async def maintenance_loop(stop_event: asyncio.Event) -> None:
    """周期性执行过期归档与任务恢复；异常不影响主服务。"""
    while not stop_event.is_set():
        try:
            with SessionLocal() as db:
                archived = memory_service.archive_expired(db)
                if archived:
                    logger.info("[memory] 生命周期归档 %d 条", archived)
            recover_pending_jobs()
        except Exception:  # noqa: BLE001
            logger.exception("[memory] 维护任务失败")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=6 * 3600)
        except asyncio.TimeoutError:
            continue
