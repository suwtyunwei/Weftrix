"""记忆服务：配置、存储、规则提取、版本与生命周期。

分层约定：
- 本模块只负责「数据与治理」：配置、增删改查、去重合并、版本、审核、归档；
- 检索与提示词注入在 memory_retrieval.py（避免把检索逻辑堆进本文件）；
- LLM 异步提取在 memory_extractor.py；
- API 在 app/api/memory.py。

记忆默认关闭：平台 enabled=False 时不提取、不注入。
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import (
    MemoryExtractionJob,
    MemoryItem,
    MemoryItemVersion,
    MemoryRetrievalLog,
    MemorySetting,
    MemoryUserSetting,
)

logger = logging.getLogger(__name__)

DEFAULT_ID = "default"
MAX_ITEMS_PER_USER = 200
MAX_CONTENT_LEN = 500

CATEGORIES = ("preference", "fact", "instruction")
MEMORY_TYPES = ("user", "episodic", "semantic", "procedural")
STATUSES = ("pending", "active", "archived", "rejected")
SCOPES = ("user", "agent", "team")

_TYPE_BY_CATEGORY = {
    "preference": "user",
    "fact": "semantic",
    "instruction": "procedural",
}

# 非真实用户主体：公开智能体统一挂在 published:<agent_id> 名下，历史定时任务可能无归属。
# 这类主体没有可归属的个人画像，禁止读写长期记忆，避免外部访客之间共享记忆。
NON_PERSONAL_PRINCIPALS = ("system",)
PUBLISHED_PREFIX = "published:"


def is_memory_principal(user_id: str | None) -> bool:
    """判断主体是否允许使用个人长期记忆（检索/注入/自动提取）。"""
    uid = (user_id or "").strip()
    if not uid or uid in NON_PERSONAL_PRINCIPALS:
        return False
    return not uid.startswith(PUBLISHED_PREFIX)


# --------------------------------------------------------------------------- #
# 配置：平台策略 + 用户个人偏好
# --------------------------------------------------------------------------- #
def get_setting(db: Session) -> MemorySetting:
    """读取平台记忆策略；不存在时创建默认行（默认关闭）。"""
    cfg = db.get(MemorySetting, DEFAULT_ID)
    if cfg is None:
        cfg = MemorySetting(
            id=DEFAULT_ID,
            enabled=False,
            auto_capture=True,
            inject_limit=12,
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    # 兼容历史脏值：permission_scope 仅允许 user/agent/team，旧值 private 归一为 user
    if cfg.permission_scope not in SCOPES:
        cfg.permission_scope = "user"
        db.commit()
        db.refresh(cfg)
    return cfg


def is_enabled(db: Session) -> bool:
    return bool(get_setting(db).enabled)


def update_setting(
    db: Session,
    *,
    enabled: bool | None = None,
    auto_capture: bool | None = None,
    inject_limit: int | None = None,
    auto_extract_mode: str | None = None,
    auto_organize: bool | None = None,
    review_policy: str | None = None,
    review_threshold: float | None = None,
    retrieval_mode: str | None = None,
    token_budget: int | None = None,
    max_recall: int | None = None,
    score_threshold: float | None = None,
    permission_scope: str | None = None,
    lifecycle_days: int | None = None,
    extraction_model_id: str | None = None,
    embedding_model_id: str | None = None,
) -> MemorySetting:
    cfg = get_setting(db)
    if enabled is not None:
        cfg.enabled = bool(enabled)
    if auto_capture is not None:
        cfg.auto_capture = bool(auto_capture)
    if inject_limit is not None:
        cfg.inject_limit = max(1, min(50, int(inject_limit)))
    if auto_extract_mode is not None:
        cfg.auto_extract_mode = auto_extract_mode if auto_extract_mode in ("rules", "hybrid") else "hybrid"
    if auto_organize is not None:
        cfg.auto_organize = bool(auto_organize)
    if review_policy is not None:
        cfg.review_policy = (
            review_policy if review_policy in ("never", "low_confidence", "all") else "low_confidence"
        )
    if review_threshold is not None:
        cfg.review_threshold = max(0.0, min(1.0, float(review_threshold)))
    if retrieval_mode is not None:
        cfg.retrieval_mode = (
            retrieval_mode if retrieval_mode in ("keyword", "embedding", "hybrid") else "hybrid"
        )
    if token_budget is not None:
        cfg.token_budget = max(100, min(8000, int(token_budget)))
    if max_recall is not None:
        cfg.max_recall = max(1, min(50, int(max_recall)))
    if score_threshold is not None:
        cfg.score_threshold = max(0.0, min(1.0, float(score_threshold)))
    if permission_scope is not None:
        cfg.permission_scope = permission_scope if permission_scope in SCOPES else "user"
    if lifecycle_days is not None:
        cfg.lifecycle_days = max(0, min(3650, int(lifecycle_days)))
    if extraction_model_id is not None:
        cfg.extraction_model_id = (extraction_model_id or "").strip()
    if embedding_model_id is not None:
        cfg.embedding_model_id = (embedding_model_id or "").strip()
    cfg.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(cfg)
    return cfg


def get_user_setting(db: Session, user_id: str) -> MemoryUserSetting:
    row = db.get(MemoryUserSetting, user_id or "")
    if row is None:
        row = MemoryUserSetting(user_id=user_id or "", enabled=True, auto_capture=True)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row = db.get(MemoryUserSetting, user_id or "")
        else:
            db.refresh(row)
    if row is None:  # 极端并发下兜底
        row = MemoryUserSetting(user_id=user_id or "", enabled=True, auto_capture=True)
    return row


def update_user_setting(
    db: Session,
    user_id: str,
    *,
    enabled: bool | None = None,
    auto_capture: bool | None = None,
    token_budget: int | None = None,
    max_recall: int | None = None,
) -> MemoryUserSetting:
    row = get_user_setting(db, user_id)
    if enabled is not None:
        row.enabled = bool(enabled)
    if auto_capture is not None:
        row.auto_capture = bool(auto_capture)
    if token_budget is not None:
        row.token_budget = max(0, min(8000, int(token_budget)))
    if max_recall is not None:
        row.max_recall = max(0, min(50, int(max_recall)))
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def effective_settings(db: Session, user_id: str) -> dict[str, Any]:
    """平台策略与个人偏好叠加；个人只能收敛预算，不能放大平台上限。"""
    policy = get_setting(db)
    pref = get_user_setting(db, user_id)
    token_budget = policy.token_budget or 800
    if pref.token_budget:
        token_budget = min(token_budget, pref.token_budget)
    max_recall = policy.max_recall or 12
    if pref.max_recall:
        max_recall = min(max_recall, pref.max_recall)
    return {
        "enabled": bool(policy.enabled and pref.enabled),
        "auto_capture": bool(policy.auto_capture and pref.auto_capture),
        "inject_limit": policy.inject_limit,
        "auto_extract_mode": policy.auto_extract_mode,
        "auto_organize": bool(policy.auto_organize),
        "review_policy": policy.review_policy,
        "review_threshold": policy.review_threshold,
        "retrieval_mode": policy.retrieval_mode,
        "token_budget": max(100, token_budget),
        "max_recall": max(1, max_recall),
        "score_threshold": policy.score_threshold,
        "permission_scope": policy.permission_scope,
        "lifecycle_days": policy.lifecycle_days,
        "extraction_model_id": policy.extraction_model_id,
        "embedding_model_id": policy.embedding_model_id,
    }


def allowed_scopes(policy_scope: str, agent_id: str | None, team_id: str | None) -> set[str]:
    """后端强制的作用域过滤：私有始终允许，Agent/团队需有对应上下文与策略。"""
    scopes = {"user"}
    if policy_scope in ("agent", "team") and agent_id:
        scopes.add("agent")
    if policy_scope == "team" and team_id:
        scopes.add("team")
    return scopes


# --------------------------------------------------------------------------- #
# 归一化 / 哈希 / 向量
# --------------------------------------------------------------------------- #
def normalize_text(text: str) -> str:
    return re.sub(r"[\s\W_]+", "", (text or "").lower())


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def trim_text(text: str) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text[:MAX_CONTENT_LEN]


def _token_set(text: str) -> set[str]:
    """轻量分词：ASCII 词 + 中文二元组，用于无向量时的相似去重。"""
    norm = normalize_text(text)
    tokens = set(re.findall(r"[a-z0-9]+", norm))
    cjk = [ch for ch in norm if "\u4e00" <= ch <= "\u9fff"]
    tokens.update("".join(cjk[i : i + 2]) for i in range(len(cjk) - 1))
    return tokens


def _lexical_similar(a: str, b: str) -> bool:
    """词面相似判断：包含关系 / 重叠系数 / Jaccard 任一命中即视为重复。"""
    na, nb = normalize_text(a), normalize_text(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    # 数字不同（版本号、序号等）视为不同事实，避免把 1.28 与 1.29 合并
    nums_a = set(re.findall(r"\d+", na))
    nums_b = set(re.findall(r"\d+", nb))
    if (nums_a or nums_b) and nums_a != nums_b:
        return False
    if min(len(na), len(nb)) >= 6 and (na in nb or nb in na):
        return True
    ta, tb = _token_set(a), _token_set(b)
    if not ta or not tb:
        return False
    inter = len(ta & tb)
    if inter / min(len(ta), len(tb)) >= 0.8:
        return True
    return inter / len(ta | tb) >= 0.65


def encode_embedding(vector: list[float] | None) -> str | None:
    if not vector:
        return None
    try:
        return json.dumps([round(float(v), 6) for v in vector])
    except (TypeError, ValueError):
        return None


def decode_embedding(raw: str | None) -> list[float]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return [float(v) for v in data] if isinstance(data, list) else []
    except (ValueError, TypeError):
        return []


def estimate_tokens(text: str) -> int:
    """轻量 token 估算：中文按 1 字≈1 token，英文/数字按 1 词≈1.3 token。"""
    raw = text or ""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", raw))
    latin = len(re.findall(r"[a-zA-Z0-9_]+", raw))
    other = max(0, len(raw) - cjk - latin * 2)
    return int(cjk + latin * 1.3 + other * 0.3)


# --------------------------------------------------------------------------- #
# 存储（旧接口兼容）
# --------------------------------------------------------------------------- #
def list_items(db: Session, user_id: str, limit: int = MAX_ITEMS_PER_USER) -> list[MemoryItem]:
    return (
        db.query(MemoryItem)
        .filter(MemoryItem.user_id == user_id)
        .order_by(MemoryItem.created_at.desc())
        .limit(limit)
        .all()
    )


def add_item(
    db: Session,
    user_id: str,
    content: str,
    category: str = "fact",
    source: str = "manual",
    session_id: str | None = None,
) -> MemoryItem | None:
    """旧版新增记忆：内容为空或与既有记忆完全重复时返回 None。"""
    text = trim_text(content)
    if not text:
        return None
    if category not in CATEGORIES:
        category = "fact"
    digest = content_hash(text)
    exists = (
        db.query(MemoryItem)
        .filter(
            MemoryItem.user_id == user_id,
            MemoryItem.content_hash == digest,
            MemoryItem.status != "archived",
        )
        .first()
    )
    if exists is not None:
        return None

    item = MemoryItem(
        user_id=user_id,
        content=text,
        category=category,
        source=source,
        session_id=session_id,
        memory_type=_TYPE_BY_CATEGORY.get(category, "semantic"),
        content_hash=digest,
    )
    db.add(item)
    _trim_capacity(db, user_id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    db.refresh(item)
    return item


def _trim_capacity(db: Session, user_id: str) -> None:
    rows = (
        db.query(MemoryItem)
        .filter(MemoryItem.user_id == user_id, MemoryItem.status != "archived")
        .order_by(MemoryItem.created_at.asc())
        .all()
    )
    overflow = len(rows) + 1 - MAX_ITEMS_PER_USER
    if overflow <= 0:
        return
    # 优先归档命中少、重要性低、时间早的记忆，避免直接删除用户数据
    for old in sorted(rows, key=lambda x: (x.hits, x.importance or 0, x.created_at))[:overflow]:
        old.status = "archived"
        old.archived_at = datetime.now(timezone.utc)


def upsert_memory(
    db: Session,
    *,
    user_id: str,
    content: str,
    memory_type: str = "semantic",
    category: str = "fact",
    source: str = "auto",
    session_id: str | None = None,
    agent_id: str | None = None,
    team_id: str | None = None,
    scope: str = "user",
    importance: float = 0.5,
    confidence: float = 0.8,
    explicit: bool = True,
    source_ref: str = "",
    embedding: list[float] | None = None,
    embedding_model: str = "",
    status: str | None = None,
    review_note: str = "",
    conflict_with: str | None = None,
    lifecycle_days: int = 0,
    changed_by: str = "system",
) -> tuple[MemoryItem | None, str]:
    """新增或合并记忆。返回 (条目, 动作)，动作：created/deduped/merged/conflict/skipped。"""
    text = trim_text(content)
    if not text:
        return None, "skipped"
    if memory_type not in MEMORY_TYPES:
        memory_type = "semantic"
    if category not in CATEGORIES:
        category = "fact"
    if scope not in SCOPES:
        scope = "user"
    digest = content_hash(text)
    now = datetime.now(timezone.utc)

    existing = (
        db.query(MemoryItem)
        .filter(MemoryItem.user_id == user_id, MemoryItem.content_hash == digest)
        .first()
    )
    if existing is not None:
        # 完全重复：只提升可信度/重要性，不重复落库；保留旧内容与版本
        write_version(db, existing, "dedupe", changed_by)
        existing.confidence = max(existing.confidence or 0, confidence)
        existing.importance = max(existing.importance or 0, importance)
        existing.hits = existing.hits or 0
        db.commit()
        db.refresh(existing)
        return existing, "deduped"

    # 词面相似去重：无向量时的主要去重路径，也用于兜住向量阈值遗漏的近重复
    candidates = (
        db.query(MemoryItem)
        .filter(
            MemoryItem.user_id == user_id,
            MemoryItem.status != "archived",
            MemoryItem.scope == scope,
            MemoryItem.memory_type == memory_type,
        )
        .order_by(MemoryItem.created_at.desc())
        .limit(200)
        .all()
    )
    for row in candidates:
        if not _lexical_similar(text, row.content or ""):
            continue
        write_version(db, row, "merge", changed_by)
        old_norm = normalize_text(row.content or "")
        if len(text) > len(row.content or "") and old_norm and old_norm in normalize_text(text):
            # 新内容更完整且包含旧内容：升级为更具体的一条，避免细节丢失
            row.content = text
            row.content_hash = digest
        row.confidence = max(row.confidence or 0, confidence)
        row.importance = max(row.importance or 0, importance)
        row.updated_at = now
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return db.get(MemoryItem, row.id), "merged"
        db.refresh(row)
        return row, "merged"

    # 语义去重：仅在同一用户、同作用域内做，避免跨权限合并
    if embedding:
        for row in (
            db.query(MemoryItem)
            .filter(
                MemoryItem.user_id == user_id,
                MemoryItem.status != "archived",
                MemoryItem.scope == scope,
                MemoryItem.embedding.isnot(None),
            )
            .all()
        ):
            score = cosine(embedding, decode_embedding(row.embedding))
            if score >= 0.92:
                write_version(db, row, "merge", changed_by)
                row.confidence = max(row.confidence or 0, confidence)
                row.importance = max(row.importance or 0, importance)
                row.updated_at = now
                db.commit()
                db.refresh(row)
                return row, "merged"

    final_status = status if status in STATUSES else "active"
    item = MemoryItem(
        user_id=user_id,
        content=text,
        category=category,
        source=source,
        session_id=session_id,
        memory_type=memory_type,
        status=final_status,
        scope=scope,
        agent_id=agent_id if scope == "agent" else None,
        team_id=team_id if scope == "team" else None,
        importance=max(0.0, min(1.0, float(importance))),
        confidence=max(0.0, min(1.0, float(confidence))),
        explicit=bool(explicit),
        content_hash=digest,
        embedding=encode_embedding(embedding),
        embedding_model=embedding_model or "",
        conflict_with=conflict_with,
        review_note=review_note or "",
        source_ref=source_ref or "",
        valid_until=(now + timedelta(days=lifecycle_days)) if lifecycle_days > 0 else None,
    )
    db.add(item)
    _trim_capacity(db, user_id)
    try:
        db.commit()
    except IntegrityError:
        # 并发下另一个任务已写入同一内容：回退为命中旧记录
        db.rollback()
        row = (
            db.query(MemoryItem)
            .filter(MemoryItem.user_id == user_id, MemoryItem.content_hash == digest)
            .first()
        )
        return (row, "deduped") if row is not None else (None, "skipped")
    db.refresh(item)
    return item, ("conflict" if conflict_with else "created")


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na <= 0 or nb <= 0:
        return 0.0
    return dot / (na * nb)


def delete_item(db: Session, user_id: str, item_id: str) -> bool:
    item = db.get(MemoryItem, item_id)
    if item is None or item.user_id != user_id:
        return False
    write_version(db, item, "delete", user_id)
    db.delete(item)
    db.commit()
    return True


def clear_items(db: Session, user_id: str) -> int:
    items = db.query(MemoryItem).filter(MemoryItem.user_id == user_id).all()
    for item in items:
        write_version(db, item, "delete", user_id)
    count = db.query(MemoryItem).filter(MemoryItem.user_id == user_id).delete()
    db.commit()
    return int(count or 0)


# --------------------------------------------------------------------------- #
# 规则提取（保留并扩展四类分类）
# --------------------------------------------------------------------------- #
_EXPLICIT = re.compile(
    r"^(?:请|麻烦)?(?:你)?(?:帮我)?(?:记住|记一下|记下|记得|记录一下)[：:，,\s]*(?P<body>.+)$"
)
_PREFERENCE = re.compile(
    r"^(?:以后|今后|后续|默认|一律|统一|我(?:更)?(?:喜欢|偏好|习惯|倾向于|不喜欢|讨厌))"
    r"(?P<body>.+)$"
)
_FACT = re.compile(r"^(?:我的|我们(?:的)?|我负责|我所在|我在|我是)(?P<body>.+)$")
_INSTRUCTION = re.compile(r"^(?:不要|别|禁止|务必|一定要|必须)(?P<body>.+)$")
_NOISE = re.compile(r"[?？]|^(?:吗|呢)|(?:是什么|为什么|怎么|如何|能不能|可不可以)")

_PROCEDURAL_HINT = re.compile(r"(步骤|流程|方法|先.+再|首先|然后|最后|执行|操作|命令|脚本)")
_EPISODIC_HINT = re.compile(r"(故障|排查|定位|根因|解决|处理|任务|事故|复盘|上线|变更)")
_USER_HINT = re.compile(r"(偏好|喜欢|习惯|默认|环境|技术栈|负责|团队|项目)")


def _classify(text: str, category: str) -> str:
    if category == "preference":
        return "user"
    if category == "instruction":
        return "procedural"
    if _PROCEDURAL_HINT.search(text):
        return "procedural"
    if _EPISODIC_HINT.search(text):
        return "episodic"
    if _USER_HINT.search(text):
        return "user"
    return "semantic"


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"[。！!？?\n；;]+", text or "")
    return [p.strip() for p in parts if p.strip()]


def extract_candidates(text: str) -> list[dict[str, Any]]:
    """从用户消息中提取候选记忆（纯规则，稳定可测，不产生模型调用）。

    返回包含 content/category/memory_type/importance/confidence/explicit。
    """
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    for sentence in _split_sentences(text):
        if len(sentence) < 3 or len(sentence) > MAX_CONTENT_LEN:
            continue
        category: str | None = None
        content = ""
        explicit = False

        m = _EXPLICIT.match(sentence)
        if m:
            body = m.group("body").strip(" ：:，,。.")
            if body and not _NOISE.search(body):
                content, category, explicit = body, "fact", True
        else:
            for pattern, cat in (
                (_INSTRUCTION, "instruction"),
                (_PREFERENCE, "preference"),
                (_FACT, "fact"),
            ):
                m = pattern.match(sentence)
                if m:
                    body = m.group("body").strip(" ：:，,。.")
                    if not body or _NOISE.search(sentence):
                        m = None
                        continue
                    content, category = sentence.strip(), cat
                    break

        if not content or category is None:
            continue
        key = normalize_text(content)
        if key in seen:
            continue
        seen.add(key)
        trimmed = trim_text(content)
        results.append(
            {
                "content": trimmed,
                "category": category,
                "memory_type": _classify(trimmed, category),
                "importance": 0.75 if explicit else 0.55,
                "confidence": 0.9 if explicit else 0.7,
                "explicit": explicit,
            }
        )
    return results


def capture_from_message(
    db: Session, user_id: str, text: str, session_id: str | None = None
) -> list[MemoryItem]:
    """旧版同步提取（保留兼容）；新链路使用 memory_extractor 异步任务。"""
    if not user_id or not (text or "").strip():
        return []
    effective = effective_settings(db, user_id)
    if not effective["enabled"] or not effective["auto_capture"]:
        return []

    saved: list[MemoryItem] = []
    for cand in extract_candidates(text):
        item, action = upsert_memory(
            db,
            user_id=user_id,
            content=cand["content"],
            memory_type=cand["memory_type"],
            category=cand["category"],
            source="auto",
            session_id=session_id,
            importance=cand["importance"],
            confidence=cand["confidence"],
            explicit=cand["explicit"],
            lifecycle_days=effective["lifecycle_days"],
        )
        if item is not None and action in ("created", "conflict"):
            saved.append(item)
    if saved:
        logger.info("[memory] 规则自动记录 %d 条 user=%s", len(saved), user_id)
    return saved


# --------------------------------------------------------------------------- #
# 版本 / 审核 / 合并 / 生命周期
# --------------------------------------------------------------------------- #
def _snapshot(item: MemoryItem) -> dict[str, Any]:
    return {
        "content": item.content,
        "category": item.category,
        "memory_type": item.memory_type,
        "status": item.status,
        "scope": item.scope,
        "importance": item.importance,
        "confidence": item.confidence,
        "explicit": item.explicit,
        "review_note": item.review_note,
        "conflict_with": item.conflict_with,
        "merged_into": item.merged_into,
        "valid_until": item.valid_until.isoformat() if item.valid_until else None,
        "agent_id": item.agent_id,
        "team_id": item.team_id,
    }


def write_version(
    db: Session, item: MemoryItem, change_type: str, changed_by: str = "system"
) -> MemoryItemVersion:
    current = (
        db.query(func.max(MemoryItemVersion.version))
        .filter(MemoryItemVersion.item_id == item.id)
        .scalar()
    ) or 0
    row = MemoryItemVersion(
        item_id=item.id,
        version=int(current) + 1,
        change_type=change_type,
        snapshot=json.dumps(_snapshot(item), ensure_ascii=False),
        changed_by=changed_by,
    )
    db.add(row)
    return row


def list_versions(db: Session, user_id: str, item_id: str) -> list[dict[str, Any]]:
    item = db.get(MemoryItem, item_id)
    if item is None or item.user_id != user_id:
        return []
    rows = (
        db.query(MemoryItemVersion)
        .filter(MemoryItemVersion.item_id == item_id)
        .order_by(MemoryItemVersion.version.desc())
        .limit(50)
        .all()
    )
    out = []
    for row in rows:
        try:
            snapshot = json.loads(row.snapshot or "{}")
        except ValueError:
            snapshot = {}
        out.append(
            {
                "id": row.id,
                "item_id": row.item_id,
                "version": row.version,
                "change_type": row.change_type,
                "changed_by": row.changed_by,
                "created_at": row.created_at,
                "snapshot": snapshot,
            }
        )
    return out


def update_item(
    db: Session,
    *,
    user_id: str,
    item_id: str,
    changed_by: str,
    content: str | None = None,
    category: str | None = None,
    memory_type: str | None = None,
    status: str | None = None,
    scope: str | None = None,
    agent_id: str | None = None,
    team_id: str | None = None,
    importance: float | None = None,
    confidence: float | None = None,
    explicit: bool | None = None,
    valid_until: datetime | None = None,
    review_note: str | None = None,
) -> MemoryItem | None:
    item = db.get(MemoryItem, item_id)
    if item is None or item.user_id != user_id:
        return None
    write_version(db, item, "edit", changed_by)
    if content is not None:
        text = trim_text(content)
        if text:
            item.content = text
            item.content_hash = content_hash(text)
            # 内容变化后旧向量失效，等待下一次提取/维护重新生成
            item.embedding = None
            item.embedding_model = ""
    if category in CATEGORIES:
        item.category = category
    if memory_type in MEMORY_TYPES:
        item.memory_type = memory_type
    if status in STATUSES:
        item.status = status
        if status == "archived":
            item.archived_at = datetime.now(timezone.utc)
        elif status == "active":
            item.archived_at = None
    if scope in SCOPES:
        item.scope = scope
        if scope == "agent":
            item.agent_id = (agent_id or item.agent_id or "")[:32] or None
        else:
            item.agent_id = None
        if scope == "team":
            item.team_id = (team_id or item.team_id or "")[:32] or None
        else:
            item.team_id = None
    else:
        if agent_id is not None:
            item.agent_id = agent_id[:32] or None
        if team_id is not None:
            item.team_id = team_id[:32] or None
    if importance is not None:
        item.importance = max(0.0, min(1.0, float(importance)))
    if confidence is not None:
        item.confidence = max(0.0, min(1.0, float(confidence)))
    if explicit is not None:
        item.explicit = bool(explicit)
    if review_note is not None:
        item.review_note = review_note[:500]
    if valid_until is not None:
        item.valid_until = valid_until
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return item


def review_item(
    db: Session, *, user_id: str, item_id: str, action: str, note: str = "", changed_by: str = ""
) -> MemoryItem | None:
    item = db.get(MemoryItem, item_id)
    if item is None or item.user_id != user_id:
        return None
    write_version(db, item, f"review:{action}", changed_by or user_id)
    now = datetime.now(timezone.utc)
    if action == "approve":
        item.status = "active"
        item.archived_at = None
        item.review_note = note or item.review_note
    elif action == "reject":
        item.status = "rejected"
        item.review_note = note or item.review_note
    elif action == "archive":
        item.status = "archived"
        item.archived_at = now
    elif action == "restore":
        item.status = "active"
        item.archived_at = None
    else:
        return None
    item.updated_at = now
    db.commit()
    db.refresh(item)
    return item


def merge_items(
    db: Session,
    *,
    user_id: str,
    source_ids: list[str],
    changed_by: str,
    content: str | None = None,
    category: str | None = None,
    memory_type: str | None = None,
) -> MemoryItem | None:
    rows = (
        db.query(MemoryItem)
        .filter(MemoryItem.user_id == user_id, MemoryItem.id.in_(source_ids))
        .all()
    )
    if not rows:
        return None
    rows.sort(key=lambda x: (x.importance, x.confidence, x.created_at), reverse=True)
    target = rows[0]
    merged_text = trim_text(content) if content else target.content
    write_version(db, target, "merge", changed_by)
    target.content = merged_text
    target.content_hash = content_hash(merged_text)
    target.embedding = None
    target.embedding_model = ""
    if category in CATEGORIES:
        target.category = category
    if memory_type in MEMORY_TYPES:
        target.memory_type = memory_type
    target.importance = max([r.importance or 0 for r in rows] + [target.importance or 0])
    target.confidence = max([r.confidence or 0 for r in rows] + [target.confidence or 0])
    target.updated_at = datetime.now(timezone.utc)
    for row in rows[1:]:
        write_version(db, row, "merge-into-target", changed_by)
        row.status = "archived"
        row.merged_into = target.id
        row.archived_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(target)
    return target


def archive_expired(db: Session, user_id: str | None = None) -> int:
    """归档已过 valid_until 的记忆；未设置有效期的旧数据不受影响。"""
    now = datetime.now(timezone.utc)
    query = db.query(MemoryItem).filter(
        MemoryItem.status == "active",
        MemoryItem.valid_until.isnot(None),
        MemoryItem.valid_until < now,
    )
    if user_id:
        query = query.filter(MemoryItem.user_id == user_id)
    rows = query.all()
    for row in rows:
        write_version(db, row, "expire", "lifecycle")
        row.status = "archived"
        row.archived_at = now
    if rows:
        db.commit()
    return len(rows)


# --------------------------------------------------------------------------- #
# 概览统计
# --------------------------------------------------------------------------- #
def attach_retrieval_run(db: Session, log_id: str, run_id: str) -> None:
    """检索发生在 run 创建前，run_id 生成后回填，便于调试页按运行追溯。"""
    row = db.get(MemoryRetrievalLog, log_id)
    if row is not None:
        row.run_id = run_id
        db.commit()


def overview(db: Session, user_id: str) -> dict[str, Any]:
    items = db.query(MemoryItem).filter(MemoryItem.user_id == user_id).all()
    by_type: dict[str, int] = {key: 0 for key in MEMORY_TYPES}
    by_status: dict[str, int] = {key: 0 for key in STATUSES}
    for item in items:
        by_type[item.memory_type or "semantic"] = by_type.get(item.memory_type or "semantic", 0) + 1
        by_status[item.status or "active"] = by_status.get(item.status or "active", 0) + 1
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    recent = [item for item in items if _aware(item.created_at) >= week_ago]
    pending = [item for item in items if item.status == "pending"]
    conflicts = [item for item in items if item.conflict_with and item.status == "pending"]
    logs = (
        db.query(MemoryRetrievalLog)
        .filter(
            MemoryRetrievalLog.user_id == user_id,
            MemoryRetrievalLog.created_at >= week_ago,
        )
        .all()
    )
    latest = (
        db.query(MemoryItem)
        .filter(MemoryItem.user_id == user_id, MemoryItem.status != "archived")
        .order_by(MemoryItem.created_at.desc())
        .limit(8)
        .all()
    )
    return {
        "total": len([i for i in items if i.status != "archived"]),
        "by_type": by_type,
        "by_status": by_status,
        "pending": len(pending),
        "conflicts": len(conflicts),
        "recent_7d": len(recent),
        "hits_total": sum(int(i.hits or 0) for i in items),
        "injected_7d": sum(int(log.injected_count or 0) for log in logs),
        "tokens_7d": sum(int(log.token_used or 0) for log in logs),
        "latest": latest,
    }


def _aware(value: datetime | None) -> datetime:
    if value is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


# --------------------------------------------------------------------------- #
# 兼容旧调用：检索/注入延迟导入，避免循环依赖
# --------------------------------------------------------------------------- #
def select_relevant(
    db: Session, user_id: str, query: str, limit: int = 12
) -> list[MemoryItem]:
    from .memory_retrieval import retrieve

    result = retrieve(db, user_id=user_id, query=query, max_recall=limit, persist_log=False)
    return [row["item"] for row in result["items"]]


def render_block(items: list[MemoryItem]) -> str:
    from .memory_retrieval import render_memory_block

    return render_memory_block(items)


def build_prompt_block(
    db: Session, user_id: str, query: str, limit: int = 12
) -> tuple[str, int, list[MemoryItem]]:
    """旧签名兼容：返回（片段, 条数, 条目）。新链路使用 build_prompt_block_v2。"""
    from .memory_retrieval import retrieve, render_memory_block

    result = retrieve(db, user_id=user_id, query=query, max_recall=limit)
    items = [row["item"] for row in result["items"]]
    return render_memory_block(items), len(items), items


def build_prompt_block_v2(
    db: Session,
    user_id: str,
    query: str,
    *,
    session_id: str | None = None,
    agent_id: str | None = None,
    team_id: str | None = None,
    recent_texts: list[str] | None = None,
) -> tuple[str, int, list[MemoryItem], dict[str, Any]]:
    from .memory_retrieval import retrieve, render_memory_block

    result = retrieve(
        db,
        user_id=user_id,
        query=query,
        session_id=session_id,
        agent_id=agent_id,
        team_id=team_id,
        recent_texts=recent_texts,
        persist_log=True,
    )
    items = [row["item"] for row in result["items"]]
    return render_memory_block(items), len(items), items, result["debug"]
