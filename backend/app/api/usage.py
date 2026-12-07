"""Token 用量统计 API：聚合轨迹中的 turn/usage 事件。

每次模型请求结束后运行时会上报一条 turn/usage（含 prompt/completion/total），
本模块按天 / 模型 / 会话聚合，供侧边栏用量卡片与详情弹窗展示。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..core.rbac import is_superuser, user_codes
from ..core.security import require_auth
from ..database import get_db
from ..models import AgentDeployment, ChatSession, TraceEvent

router = APIRouter(prefix="/api/usage", tags=["usage"])

_RECENT_LIMIT = 20


def _empty() -> dict:
    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "calls": 0}


def _add(bucket: dict, item: dict) -> None:
    bucket["prompt_tokens"] += item["prompt_tokens"]
    bucket["completion_tokens"] += item["completion_tokens"]
    bucket["total_tokens"] += item["total_tokens"]
    bucket["calls"] += item["calls"]


def _local_date(created_at: datetime, tz: timezone) -> date:
    """库里存的是 UTC（SQLite 取出后为 naive），统一按调用方时区折算到本地日期。"""
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return created_at.astimezone(tz).date()


def build_usage_stats(
    events: list,
    session_titles: dict[str, str],
    *,
    days: int,
    tz_offset: int,
    now: datetime | None = None,
    session_users: dict[str, str] | None = None,
    agent_names: dict[str, str] | None = None,
) -> dict:
    """把 turn/usage 事件聚合成：今日 / 区间总量 / 每日趋势 / 模型分布 / 会话分布 / 最近调用。

    tz_offset 取前端 `new Date().getTimezoneOffset()`（UTC+8 为 -480）。
    session_users 提供「会话 id → 归属用户」映射时，额外输出 by_user 用户排行（管理员视图）；
    对外发布智能体的会话归属为 published:<agent_id>，单独聚合到 by_agent，
    避免把内部归属标识混进用户排行。
    """
    tz = timezone(timedelta(minutes=-tz_offset))
    base = now or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    now_local = base.astimezone(tz)
    today = now_local.date()
    start = today - timedelta(days=days - 1)

    by_day: dict[date, dict] = {start + timedelta(days=i): _empty() for i in range(days)}
    by_model: dict[str, dict] = {}
    by_session: dict[str, dict] = {}
    by_user: dict[str, dict] = {}
    by_agent: dict[str, dict] = {}
    total = _empty()
    recent: list[dict] = []
    users = session_users or {}
    agents = agent_names or {}
    # 事件按 id 倒序传入：最近调用在前
    for event in events:
        payload = event.payload or {}
        prompt_tokens = int(payload.get("prompt_tokens") or 0)
        completion_tokens = int(payload.get("completion_tokens") or 0)
        total_tokens = int(payload.get("total_tokens") or 0) or prompt_tokens + completion_tokens
        if not total_tokens:
            continue
        item = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "calls": 1,
        }
        day = _local_date(event.created_at, tz)
        model = str(payload.get("model") or "未知模型")
        session_id = getattr(event, "session_id", "") or ""
        title = session_titles.get(session_id) or (session_id[:8] or "未知会话")
        owner = users.get(session_id) or ""
        if session_users is not None:
            if owner.startswith("published:"):
                # 对外智能体会话没有真实用户身份，按智能体维度单独排行
                agent_id = owner.split(":", 1)[1]
                agent_name = (
                    agents.get(agent_id) or f"已删除的智能体 ({agent_id[:8]})"
                )
                _add(
                    by_agent.setdefault(
                        agent_id,
                        {"agent_id": agent_id, "agent": agent_name, **_empty()},
                    ),
                    item,
                )
            else:
                user_key = owner or "（未归属/旧数据）"
                _add(by_user.setdefault(user_key, {"user": user_key, **_empty()}), item)

        _add(total, item)
        _add(by_model.setdefault(model, {"model": model, **_empty()}), item)
        _add(
            by_session.setdefault(session_id, {"session_id": session_id, "title": title, **_empty()}),
            item,
        )
        if day in by_day:
            _add(by_day[day], item)
        if len(recent) < _RECENT_LIMIT:
            recent.append(
                {
                    "time": (
                        event.created_at.replace(tzinfo=timezone.utc)
                        if event.created_at.tzinfo is None
                        else event.created_at
                    )
                    .astimezone(tz)
                    .isoformat(timespec="seconds"),
                    "model": model,
                    "session_id": session_id,
                    "session_title": title,
                    "run_id": getattr(event, "run_id", ""),
                    **item,
                }
            )

    def _desc(rows: list[dict]) -> list[dict]:
        return sorted(rows, key=lambda r: r["total_tokens"], reverse=True)

    return {
        "updated_at": now_local.isoformat(timespec="seconds"),
        "range_days": days,
        "today": {"date": today.isoformat(), **by_day[today]},
        "total": total,
        "by_day": [{"date": d.isoformat(), **v} for d, v in sorted(by_day.items())],
        "by_model": _desc(list(by_model.values())),
        "by_session": _desc(list(by_session.values()))[:8],
        "by_user": _desc(list(by_user.values()))[:8],
        "by_agent": _desc(list(by_agent.values()))[:8],
        "recent": recent,
    }


@router.get("/stats")
def usage_stats(
    days: int = Query(default=14, ge=1, le=90),
    tz_offset: int = Query(default=0, ge=-840, le=840, description="时区偏移，取 getTimezoneOffset()"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Token 用量统计（按用户隔离）。

    - 普通用户：只统计自己创建的会话产生的用量；
    - 管理员（admin 或拥有超级管理员权限码）：统计全部用户用量，
      并附带 by_user 用户排行，便于按用户核对消耗。
    """
    is_admin = username == "admin" or is_superuser(user_codes(db, username))
    query = db.query(TraceEvent).filter(TraceEvent.event_type == "turn/usage")
    if not is_admin:
        # 会话隔离：非管理员仅统计本人会话；user_id 为空的旧数据视为管理员/未归属，不对普通用户开放
        query = query.join(ChatSession, ChatSession.id == TraceEvent.session_id).filter(
            ChatSession.user_id == username
        )
    events = query.order_by(TraceEvent.id.desc()).limit(20000).all()
    session_ids = {e.session_id for e in events if e.session_id}
    titles: dict[str, str] = {}
    users: dict[str, str] = {}
    agent_names: dict[str, str] = {}
    if session_ids:
        rows = (
            db.query(ChatSession.id, ChatSession.title, ChatSession.user_id)
            .filter(ChatSession.id.in_(session_ids))
            .all()
        )
        titles = {row[0]: row[1] for row in rows}
        users = {row[0]: (row[2] or "") for row in rows}
        agent_ids = {
            owner.split(":", 1)[1]
            for owner in users.values()
            if owner.startswith("published:")
        }
        if agent_ids:
            agent_rows = (
                db.query(AgentDeployment.agent_id, AgentDeployment.name)
                .filter(AgentDeployment.agent_id.in_(agent_ids))
                .all()
            )
            agent_names = {row[0]: row[1] for row in agent_rows}
    result = build_usage_stats(
        events,
        titles,
        days=days,
        tz_offset=tz_offset,
        session_users=users if is_admin else None,
        agent_names=agent_names,
    )
    result["is_admin"] = is_admin
    return result
