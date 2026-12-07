"""定时任务调度：按周期 / 间隔 / 单次自动执行提示词。

与告警复用 RunManager 与运行时上下文：
- 每个任务每次触发创建一个独立会话，便于在「会话历史」中回看执行过程；
- 任务可指定模型、Agent 预设（召唤专家）与额外技能；
- 单次任务执行后自动暂停；设置了有效期的任务过期后自动暂停。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone

from ..config import settings
from ..database import SessionLocal
from ..models import ChatSession, Message, ScheduledTask, Skill
from .run_manager import run_manager
from .runtime_context import build_runtime_context
from .skills import build_skill_fragment

logger = logging.getLogger("aiops.scheduled_tasks")

# 服务器本地时区（daily_time 按本地时间解释，部署在 Asia/Shanghai 即北京时间）
_LOCAL_TZ = datetime.now().astimezone().tzinfo or timezone.utc
_SCAN_INTERVAL = 20.0


def _utc(dt: datetime | str | None) -> datetime | None:
    """兼容 ORM 中可能以字符串形式存在的 ISO 时间。"""
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _expired(task: ScheduledTask, now: datetime) -> bool:
    """有效期按本地自然日判断：当天仍可执行，次日过期。"""
    if not task.valid_until:
        return False
    try:
        until = date.fromisoformat(task.valid_until)
    except ValueError:
        return False
    return now.astimezone(_LOCAL_TZ).date() > until


def _next_daily(daily_time: str, now: datetime) -> datetime:
    """下一次「每天 HH:MM」的 UTC 时刻。"""
    try:
        hour, minute = (int(part) for part in daily_time.split(":"))
    except (TypeError, ValueError):
        hour, minute = 9, 0
    local_now = now.astimezone(_LOCAL_TZ)
    candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= local_now:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


def compute_next_run(
    task: ScheduledTask, now: datetime | None = None, *, after_run: bool = False
) -> datetime | None:
    """计算下一次触发时刻；返回 None 表示不再调度。

    - 单次任务：未执行时返回 run_at，执行后返回 None；
    - 按间隔：上次执行 + 间隔；从未执行过则从当前时间起算；
    - 周期任务：下一次本地 daily_time。
    """
    now = now or datetime.now(timezone.utc)
    if task.schedule_type == "once":
        return None if after_run else _utc(task.run_at)
    if task.schedule_type == "interval":
        base = _utc(task.last_run_at) if (after_run or task.last_run_at) else now
        if base is None:
            base = now
        return base + timedelta(minutes=max(1, task.interval_minutes))
    return _next_daily(task.daily_time, now)


def _selected_skills(db, task: ScheduledTask) -> list[Skill]:
    """任务额外选择的技能（停用的不注入）。"""
    if not task.skill_ids:
        return []
    return (
        db.query(Skill)
        .filter(Skill.id.in_(list(task.skill_ids)), Skill.enabled.is_(True))
        .all()
    )


async def run_task(task_id: str) -> dict:
    """执行一次定时任务（调度触发与手动「运行」共用）。"""
    db = SessionLocal()
    session_id = ""
    prompt = ""
    try:
        task = db.get(ScheduledTask, task_id)
        if task is None:
            raise KeyError(f"定时任务不存在: {task_id}")
        prompt = task.prompt
        session = ChatSession(
            user_id=task.created_by or "system",
            title=f"定时任务: {task.name}"[:128],
            model_config_id=task.model_config_id,
            preset_id=task.preset_id,
        )
        db.add(session)
        db.flush()
        session_id = session.id
        user_message = Message(
            session_id=session_id,
            role="user",
            content_blocks=[{"type": "text", "text": prompt}],
        )
        db.add(user_message)
        task.last_run_at = datetime.now(timezone.utc)
        task.last_status = "running"
        task.last_session_id = session_id
        db.commit()
        context = build_runtime_context(db, session, prompt)
        # 预设绑定的技能已由上下文注入；任务额外选择的技能在此追加
        extra = _selected_skills(db, task)
        if extra:
            fragment = build_skill_fragment(extra)
            if fragment:
                context.system_prompt = f"{(context.system_prompt or '').rstrip()}{fragment}".strip()
        # 与普通对话保持一致的异步记忆提取；任务归属到创建者，无归属任务跳过。
        try:
            from . import memory_extractor

            memory_extractor.queue_extraction(
                db,
                user_id=session.user_id or "",
                text=prompt,
                session_id=session_id,
                message_id=user_message.id,
                model_config_id=context.model_config_id,
                agent_id=context.agent_id,
            )
        except Exception:  # noqa: BLE001 - 记忆是增强能力，不能阻断定时任务
            logger.exception("定时任务记忆提取投递失败，已跳过")
    except Exception as exc:  # noqa: BLE001 - 单次失败不影响调度循环
        logger.exception("scheduled task %s prepare failed", task_id)
        db.close()
        _finish(task_id, "error", f"定时任务准备失败: {exc}", session_id)
        return {
            "task_id": task_id,
            "session_id": session_id,
            "status": "error",
            "result": f"定时任务准备失败: {exc}",
        }
    finally:
        db.close()

    status = "error"
    output = ""
    try:
        result = await run_manager.run_to_completion(
            SessionLocal, session_id, [{"type": "text", "text": prompt}], context
        )
        status = (result.finish_reason if result else None) or "completed"
        output = (result.final_response if result else "") or ""
    except Exception as exc:  # noqa: BLE001
        logger.exception("scheduled task %s run failed", task_id)
        status = "error"
        output = f"定时任务执行失败: {exc}"

    _finish(task_id, status, output, session_id)
    return {
        "task_id": task_id,
        "session_id": session_id,
        "status": status,
        "result": output,
    }


def _finish(task_id: str, status: str, output: str, session_id: str) -> None:
    """落库执行结果，并推进下一次调度时间。"""
    db = SessionLocal()
    try:
        task = db.get(ScheduledTask, task_id)
        if task is None:
            return
        now = datetime.now(timezone.utc)
        task.last_status = status
        task.last_result = output[:4000]
        if session_id:
            task.last_session_id = session_id
        if task.schedule_type == "once":
            task.enabled = False
            task.next_run_at = None
        else:
            task.next_run_at = compute_next_run(task, now, after_run=True)
            if _expired(task, now):
                task.enabled = False
                task.next_run_at = None
        db.commit()
    finally:
        db.close()


class ScheduledTaskScheduler:
    """轻量 asyncio 调度器：每 20 秒扫描一次到期任务。"""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self._active: set[str] = set()

    async def start(self) -> None:
        if self._running or not settings.scheduled_tasks_enabled:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("scheduled task scheduler started (interval=%ss)", _SCAN_INTERVAL)

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while self._running:
            try:
                await self._tick()
            except Exception:  # noqa: BLE001
                logger.exception("scheduled task loop error")
            await asyncio.sleep(_SCAN_INTERVAL)

    async def _tick(self) -> None:
        now = datetime.now(timezone.utc)
        db = SessionLocal()
        try:
            tasks = db.query(ScheduledTask).filter(ScheduledTask.enabled.is_(True)).all()
            for task in tasks:
                if task.id in self._active:
                    continue
                if _expired(task, now):
                    task.enabled = False
                    task.next_run_at = None
                    db.commit()
                    continue
                next_run = _utc(task.next_run_at)
                if next_run is None or next_run > now:
                    continue
                # 先推进下一次时间，避免本轮重复触发
                task.next_run_at = compute_next_run(task, now, after_run=True)
                if task.schedule_type == "once":
                    task.next_run_at = None
                db.commit()
                self._active.add(task.id)
                asyncio.create_task(self._execute(task.id))
        finally:
            db.close()

    async def _execute(self, task_id: str) -> None:
        try:
            await run_task(task_id)
        finally:
            self._active.discard(task_id)


scheduled_task_scheduler = ScheduledTaskScheduler()
