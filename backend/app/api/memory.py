"""记忆 API：个人记忆、平台策略、Memory Center 管理与检索调试。

权限边界：
- /api/memory/** 由全局 RBAC 中间件强制登录与权限码；
- 平台策略写操作要求 memory.admin（超管 * 自动放行）；
- 个人接口只操作当前登录用户的数据；管理员可通过 user_id 查看指定用户；
- 团队作用域写入要求 memory.team。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core import memory_service
from ..core.rbac import has_permission
from ..core.security import require_auth
from ..database import get_db
from ..models import MemoryItem, MemoryRetrievalLog
from ..schemas import (
    MemoryCenterItemOut,
    MemoryCenterItemUpdate,
    MemoryCenterListOut,
    MemoryConfigIn,
    MemoryConfigOut,
    MemoryItemIn,
    MemoryItemOut,
    MemoryMergeIn,
    MemoryOverviewOut,
    MemoryPolicyIn,
    MemoryPolicyOut,
    MemoryPreferenceIn,
    MemoryPreferenceOut,
    MemoryRetrievalDebugOut,
    MemoryRetrievalLogOut,
    MemoryReviewIn,
    MemoryVersionOut,
)

router = APIRouter(prefix="/api/memory", tags=["memory"])


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def _policy_out(cfg) -> MemoryPolicyOut:
    return MemoryPolicyOut(
        enabled=cfg.enabled,
        auto_capture=cfg.auto_capture,
        inject_limit=cfg.inject_limit,
        auto_extract_mode=cfg.auto_extract_mode,
        auto_organize=cfg.auto_organize,
        review_policy=cfg.review_policy,
        review_threshold=cfg.review_threshold,
        retrieval_mode=cfg.retrieval_mode,
        token_budget=cfg.token_budget,
        max_recall=cfg.max_recall,
        score_threshold=cfg.score_threshold,
        permission_scope=cfg.permission_scope,
        lifecycle_days=cfg.lifecycle_days,
        extraction_model_id=cfg.extraction_model_id,
        embedding_model_id=cfg.embedding_model_id,
        updated_at=cfg.updated_at,
    )


def _pref_out(pref) -> MemoryPreferenceOut:
    return MemoryPreferenceOut(
        enabled=pref.enabled,
        auto_capture=pref.auto_capture,
        token_budget=pref.token_budget,
        max_recall=pref.max_recall,
        updated_at=pref.updated_at,
    )


def _target_user(db: Session, username: str, user_id: str | None) -> str:
    target = (user_id or "").strip()
    if target and target != username and not has_permission(db, username, "memory.admin"):
        raise HTTPException(status_code=403, detail="仅管理员可查看其他用户的记忆")
    return target or username


def _assert_scope_permission(db: Session, username: str, scope: str) -> None:
    if scope == "team" and not has_permission(db, username, "memory.team"):
        raise HTTPException(status_code=403, detail="当前账号未开通团队共享记忆权限")


# --------------------------------------------------------------------------- #
# 兼容旧接口：/config 现在读写个人偏好
# --------------------------------------------------------------------------- #
@router.get("/config", response_model=MemoryConfigOut)
def get_config(
    username: str = Depends(require_auth), db: Session = Depends(get_db)
) -> MemoryConfigOut:
    # 兼容旧接口：/config 读取平台级策略（普通用户只读）
    policy = memory_service.get_setting(db)
    return MemoryConfigOut(
        enabled=policy.enabled,
        auto_capture=policy.auto_capture,
        inject_limit=policy.inject_limit,
        updated_at=policy.updated_at,
    )


@router.put("/config", response_model=MemoryConfigOut)
def save_config(
    body: MemoryConfigIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryConfigOut:
    # 旧接口写平台策略，必须管理员；普通用户请使用 /preferences
    if not has_permission(db, username, "memory.admin"):
        raise HTTPException(status_code=403, detail="仅平台管理员可修改全局记忆配置")
    policy = memory_service.update_setting(
        db,
        enabled=body.enabled,
        auto_capture=body.auto_capture,
        inject_limit=body.inject_limit,
    )
    return MemoryConfigOut(
        enabled=policy.enabled,
        auto_capture=policy.auto_capture,
        inject_limit=policy.inject_limit,
        updated_at=policy.updated_at,
    )


# --------------------------------------------------------------------------- #
# 个人偏好 / 平台策略
# --------------------------------------------------------------------------- #
@router.get("/preferences", response_model=MemoryPreferenceOut)
def get_preferences(
    username: str = Depends(require_auth), db: Session = Depends(get_db)
) -> MemoryPreferenceOut:
    return _pref_out(memory_service.get_user_setting(db, username))


@router.put("/preferences", response_model=MemoryPreferenceOut)
def save_preferences(
    body: MemoryPreferenceIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryPreferenceOut:
    pref = memory_service.update_user_setting(
        db,
        username,
        enabled=body.enabled,
        auto_capture=body.auto_capture,
        token_budget=body.token_budget,
        max_recall=body.max_recall,
    )
    return _pref_out(pref)


@router.get("/policy", response_model=MemoryPolicyOut)
def get_policy(
    username: str = Depends(require_auth), db: Session = Depends(get_db)
) -> MemoryPolicyOut:
    return _policy_out(memory_service.get_setting(db))


@router.put("/policy", response_model=MemoryPolicyOut)
def save_policy(
    body: MemoryPolicyIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryPolicyOut:
    if not has_permission(db, username, "memory.admin"):
        raise HTTPException(status_code=403, detail="仅平台管理员可修改记忆运行策略")
    cfg = memory_service.update_setting(
        db,
        enabled=body.enabled,
        auto_capture=body.auto_capture,
        inject_limit=body.inject_limit,
        auto_extract_mode=body.auto_extract_mode,
        auto_organize=body.auto_organize,
        review_policy=body.review_policy,
        review_threshold=body.review_threshold,
        retrieval_mode=body.retrieval_mode,
        token_budget=body.token_budget,
        max_recall=body.max_recall,
        score_threshold=body.score_threshold,
        permission_scope=body.permission_scope,
        lifecycle_days=body.lifecycle_days,
        extraction_model_id=body.extraction_model_id,
        embedding_model_id=body.embedding_model_id,
    )
    return _policy_out(cfg)


# --------------------------------------------------------------------------- #
# 旧版个人记忆条目
# --------------------------------------------------------------------------- #
@router.get("/items", response_model=list[MemoryItemOut])
def list_items(
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[MemoryItemOut]:
    items = memory_service.list_items(db, username)
    return [MemoryItemOut.model_validate(item) for item in items]


@router.post("/items", response_model=MemoryItemOut, status_code=201)
def create_item(
    body: MemoryItemIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryItemOut:
    _assert_scope_permission(db, username, body.scope)
    policy = memory_service.get_setting(db)
    item, action = memory_service.upsert_memory(
        db,
        user_id=username,
        content=body.content,
        memory_type=body.memory_type or "semantic",
        category=body.category,
        source="manual",
        scope=body.scope,
        agent_id=body.agent_id,
        team_id=body.team_id,
        importance=body.importance,
        confidence=body.confidence,
        explicit=body.explicit,
        status="active",
        lifecycle_days=policy.lifecycle_days,
        changed_by=username,
    )
    if item is None or action in ("deduped", "merged"):
        raise HTTPException(status_code=400, detail="内容为空或已存在相同记忆")
    return MemoryItemOut.model_validate(item)


@router.delete("/items/{item_id}")
def delete_item(
    item_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    if not memory_service.delete_item(db, username, item_id):
        raise HTTPException(status_code=404, detail="记忆不存在")
    return {"ok": True}


@router.delete("/items")
def clear_items(
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return {"deleted": memory_service.clear_items(db, username)}


# --------------------------------------------------------------------------- #
# Memory Center：概览 / 列表 / 编辑 / 审核 / 合并 / 版本
# --------------------------------------------------------------------------- #
@router.get("/center/overview", response_model=MemoryOverviewOut)
def center_overview(
    user_id: str | None = Query(default=None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryOverviewOut:
    target = _target_user(db, username, user_id)
    data = memory_service.overview(db, target)
    data["latest"] = [MemoryCenterItemOut.model_validate(row) for row in data["latest"]]
    return MemoryOverviewOut(**data)


@router.get("/center/items", response_model=MemoryCenterListOut)
def center_items(
    memory_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    scope: str | None = Query(default=None),
    q: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    user_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryCenterListOut:
    target = _target_user(db, username, user_id)
    query = db.query(MemoryItem).filter(MemoryItem.user_id == target)
    if memory_type:
        query = query.filter(MemoryItem.memory_type == memory_type)
    if status:
        query = query.filter(MemoryItem.status == status)
    if scope:
        query = query.filter(MemoryItem.scope == scope)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(or_(MemoryItem.content.ilike(pattern), MemoryItem.review_note.ilike(pattern)))
    if date_from:
        try:
            query = query.filter(MemoryItem.created_at >= datetime.fromisoformat(date_from))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="date_from 格式错误") from exc
    if date_to:
        try:
            query = query.filter(MemoryItem.created_at <= datetime.fromisoformat(date_to))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="date_to 格式错误") from exc
    total = query.count()
    rows = (
        query.order_by(MemoryItem.updated_at.desc(), MemoryItem.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return MemoryCenterListOut(
        items=[MemoryCenterItemOut.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.put("/center/items/{item_id}", response_model=MemoryCenterItemOut)
def center_update_item(
    item_id: str,
    body: MemoryCenterItemUpdate,
    user_id: str | None = Query(default=None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryCenterItemOut:
    target = _target_user(db, username, user_id)
    if body.scope:
        _assert_scope_permission(db, username, body.scope)
    item = memory_service.update_item(
        db,
        user_id=target,
        item_id=item_id,
        changed_by=username,
        content=body.content,
        category=body.category,
        memory_type=body.memory_type,
        status=body.status,
        scope=body.scope,
        agent_id=body.agent_id,
        team_id=body.team_id,
        importance=body.importance,
        confidence=body.confidence,
        explicit=body.explicit,
        valid_until=body.valid_until,
        review_note=body.review_note,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="记忆不存在")
    return MemoryCenterItemOut.model_validate(item)


@router.post("/center/items/{item_id}/review", response_model=MemoryCenterItemOut)
def center_review_item(
    item_id: str,
    body: MemoryReviewIn,
    user_id: str | None = Query(default=None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryCenterItemOut:
    target = _target_user(db, username, user_id)
    item = memory_service.review_item(
        db,
        user_id=target,
        item_id=item_id,
        action=body.action,
        note=body.note,
        changed_by=username,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="记忆不存在")
    return MemoryCenterItemOut.model_validate(item)


@router.post("/center/items/merge", response_model=MemoryCenterItemOut)
def center_merge_items(
    body: MemoryMergeIn,
    user_id: str | None = Query(default=None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryCenterItemOut:
    target = _target_user(db, username, user_id)
    item = memory_service.merge_items(
        db,
        user_id=target,
        source_ids=body.source_ids,
        changed_by=username,
        content=body.content,
        category=body.category,
        memory_type=body.memory_type,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="未找到可合并的记忆")
    return MemoryCenterItemOut.model_validate(item)


@router.get("/center/items/{item_id}/versions", response_model=list[MemoryVersionOut])
def center_item_versions(
    item_id: str,
    user_id: str | None = Query(default=None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[MemoryVersionOut]:
    target = _target_user(db, username, user_id)
    rows = memory_service.list_versions(db, target, item_id)
    return [MemoryVersionOut(**row) for row in rows]


# --------------------------------------------------------------------------- #
# 检索调试
# --------------------------------------------------------------------------- #
@router.get("/center/retrieval/debug", response_model=MemoryRetrievalDebugOut)
def retrieval_debug(
    q: str = Query(min_length=1, max_length=2000),
    agent_id: str | None = Query(default=None),
    team_id: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    max_recall: int | None = Query(default=None, ge=1, le=50),
    token_budget: int | None = Query(default=None, ge=100, le=8000),
    threshold: float | None = Query(default=None, ge=0, le=1),
    user_id: str | None = Query(default=None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryRetrievalDebugOut:
    from ..core.memory_retrieval import retrieve

    target = _target_user(db, username, user_id)
    result = retrieve(
        db,
        user_id=target,
        query=q,
        agent_id=agent_id,
        team_id=team_id,
        mode=mode,
        max_recall=max_recall,
        token_budget=token_budget,
        threshold=threshold,
        persist_log=True,
        respect_enabled=False,
    )
    return MemoryRetrievalDebugOut(**result["debug"])


@router.get("/center/retrieval/logs", response_model=list[MemoryRetrievalLogOut])
def retrieval_logs(
    limit: int = Query(default=20, ge=1, le=100),
    user_id: str | None = Query(default=None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[MemoryRetrievalLogOut]:
    target = _target_user(db, username, user_id)
    rows = (
        db.query(MemoryRetrievalLog)
        .filter(MemoryRetrievalLog.user_id == target)
        .order_by(MemoryRetrievalLog.created_at.desc())
        .limit(limit)
        .all()
    )
    out: list[MemoryRetrievalLogOut] = []
    for row in rows:
        try:
            recall = json.loads(row.recall_json or "[]")
        except ValueError:
            recall = []
        try:
            skipped = json.loads(row.skipped_json or "[]")
        except ValueError:
            skipped = []
        out.append(
            MemoryRetrievalLogOut(
                id=row.id,
                user_id=row.user_id,
                session_id=row.session_id,
                run_id=row.run_id,
                query=row.query,
                latency_ms=row.latency_ms,
                token_used=row.token_used,
                injected_count=row.injected_count,
                recall=recall if isinstance(recall, list) else [],
                skipped=skipped if isinstance(skipped, list) else [],
                created_at=row.created_at,
            )
        )
    return out


@router.post("/center/maintenance/archive")
def center_archive_expired(
    user_id: str | None = Query(default=None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    target = _target_user(db, username, user_id)
    return {"archived": memory_service.archive_expired(db, target)}
