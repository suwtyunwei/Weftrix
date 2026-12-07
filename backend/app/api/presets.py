"""Preset（预设提示词）API：CRUD + 激活。"""
from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import settings
from ..core.rbac import scope_union, user_codes
from ..core.security import require_auth
from ..database import get_db
from ..models import AgentDeployment, ChatSession, Preset, Skill
from ..schemas import PresetIn, PresetOut

router = APIRouter(prefix="/api/presets", tags=["presets"])


def _get(db: Session, preset_id: str) -> Preset:
    preset = db.get(Preset, preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail="Preset 不存在")
    return preset


def _ensure_name_free(db: Session, name: str, exclude_id: str | None = None) -> None:
    query = db.query(Preset).filter(Preset.name == name)
    if exclude_id:
        query = query.filter(Preset.id != exclude_id)
    if query.first():
        raise HTTPException(status_code=409, detail=f"Preset 名已存在: {name}")


def _ensure_skills_exist(db: Session, skill_ids: list[str] | None) -> None:
    """绑定校验：不允许绑定不存在的技能，避免运行时静默失效。"""
    if not skill_ids:
        return
    found = {row[0] for row in db.query(Skill.id).filter(Skill.id.in_(skill_ids)).all()}
    missing = [skill_id for skill_id in skill_ids if skill_id not in found]
    if missing:
        raise HTTPException(status_code=400, detail=f"技能不存在: {', '.join(missing)}")


@router.get("", response_model=list[PresetOut])
def list_presets(
    mode: str | None = None,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[Preset]:
    # hidden 为版本灰度物化的内部预设，不对用户展示
    query = db.query(Preset).filter(Preset.hidden.is_(False))
    if mode:
        query = query.filter(Preset.mode == mode)
    rows = query.order_by(Preset.created_at).all()
    all_granted, ids = scope_union(
        user_codes(db, username), "presets.read", "presets.manage"
    )
    if not all_granted:
        rows = [row for row in rows if row.id in ids]
    return rows


@router.post("", response_model=PresetOut, status_code=201)
def create_preset(body: PresetIn, db: Session = Depends(get_db)) -> Preset:
    _ensure_name_free(db, body.name)
    _ensure_skills_exist(db, body.skill_ids)
    preset = Preset(**body.model_dump())
    if db.query(Preset).count() == 0:
        preset.is_active = True
    db.add(preset)
    db.commit()
    db.refresh(preset)
    return preset


@router.put("/{preset_id}", response_model=PresetOut)
def update_preset(preset_id: str, body: PresetIn, db: Session = Depends(get_db)) -> Preset:
    preset = _get(db, preset_id)
    # 重名校验（排除自身），避免唯一约束触发 500
    _ensure_name_free(db, body.name, exclude_id=preset_id)
    _ensure_skills_exist(db, body.skill_ids)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(preset, field, value)
    db.commit()
    db.refresh(preset)
    return preset


@router.post("/{preset_id}/activate", response_model=PresetOut)
def activate_preset(preset_id: str, db: Session = Depends(get_db)) -> Preset:
    preset = _get(db, preset_id)
    db.query(Preset).update({Preset.is_active: False})
    preset.is_active = True
    db.commit()
    db.refresh(preset)
    return preset


@router.delete("/{preset_id}", status_code=204)
def delete_preset(preset_id: str, db: Session = Depends(get_db)) -> None:
    preset = _get(db, preset_id)
    was_active = preset.is_active
    # 解绑引用该 Preset 的会话，避免留下失效 preset_id
    db.query(ChatSession).filter(ChatSession.preset_id == preset_id).update(
        {ChatSession.preset_id: None}, synchronize_session=False
    )
    # 已发布智能体依赖该预设：删除预设时同步下线，避免留下无法运行的发布记录
    db.query(AgentDeployment).filter(AgentDeployment.preset_id == preset_id).delete(
        synchronize_session=False
    )
    db.delete(preset)
    db.flush()
    # 删除该 Preset 的 MCP patch 目录，避免磁盘残留
    shutil.rmtree(settings.patches_dir / f"preset-{preset_id}", ignore_errors=True)
    # 删除的若是默认 Preset，自动提升最早的一条，保证始终存在默认项
    if was_active:
        fallback = db.query(Preset).order_by(Preset.created_at).first()
        if fallback is not None:
            fallback.is_active = True
    db.commit()
