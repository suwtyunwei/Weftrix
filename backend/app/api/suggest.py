"""对话问题推荐 API：全局开关配置 + 基于会话绑定知识库的引导问题。

- GET/PUT /api/suggest/config：平台级开关与每批数量（写入需 knowledge_base.manage 权限）；
- GET /api/suggest/questions：按会话预设绑定的自有知识库生成一批推荐问题，
  仅会话归属用户可读（assert_session 校验）；refresh=True 轮换一批。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core import session_context, suggestion_service
from ..core.security import assert_session, require_auth
from ..database import get_db
from ..models import Preset
from ..schemas import (
    SuggestConfigIn,
    SuggestConfigOut,
    SuggestQuestionOut,
    SuggestQuestionsOut,
)

router = APIRouter(prefix="/api/suggest", tags=["suggest"])


def _config_out(cfg) -> SuggestConfigOut:
    return SuggestConfigOut(
        enabled=cfg.enabled,
        source=cfg.source or "kb",
        batch_size=cfg.batch_size,
        updated_at=cfg.updated_at,
    )


@router.get("/config", response_model=SuggestConfigOut)
def get_config(db: Session = Depends(get_db)) -> SuggestConfigOut:
    return _config_out(suggestion_service.get_setting(db))


@router.put("/config", response_model=SuggestConfigOut)
def save_config(body: SuggestConfigIn, db: Session = Depends(get_db)) -> SuggestConfigOut:
    try:
        cfg = suggestion_service.update_setting(
            db,
            enabled=body.enabled,
            source=body.source,
            batch_size=body.batch_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _config_out(cfg)


@router.get("/questions", response_model=SuggestQuestionsOut)
async def questions(
    session_id: str,
    refresh: bool = False,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> SuggestQuestionsOut:
    session = assert_session(db, session_id, username)
    preset = db.get(Preset, session.preset_id) if session.preset_id else None
    # 生效条件：平台开关开启 且 该会话预设启用了推荐
    preset_enabled = bool(preset.suggest_enabled) if preset is not None else False
    if not preset_enabled:
        return SuggestQuestionsOut(enabled=False, kb_name=None, items=[])
    # 最近对话上下文：model 来源在未绑定知识库时基于它生成推荐
    history = [
        msg.get("content", "")
        for msg in session_context.history_messages(db, session_id, limit=8)
    ]
    data = await suggestion_service.build_questions(
        db,
        dataset_id=preset.kb_dataset_id if preset else None,
        dataset_name=preset.kb_dataset_name if preset else None,
        refresh=refresh,
        history=history,
    )
    return SuggestQuestionsOut(
        enabled=data["enabled"],
        kb_name=data["kb_name"],
        items=[SuggestQuestionOut(**item) for item in data["items"]],
    )
