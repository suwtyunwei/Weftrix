"""对外智能体公开接口：API 调用 / 网页 Widget 会话（独立受限凭证）。

安全边界：
- 只接受该智能体的 api_key 或 widget_token，二者都不能访问平台管理 API；
- widget_token 只能读取自己的外观配置并发起会话；
- 配置了域名白名单时，浏览器来源必须命中白名单；
- 会话统一挂在 ``published:<agent_id>`` 名下，与平台用户会话隔离。
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import secrets
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from ..core import agent_factory, workspace_tools
from ..core.run_manager import run_manager
from ..core.runtime_context import build_runtime_context
from ..database import SessionLocal, get_db
from ..models import (
    AgentCallLog,
    AgentDeployment,
    AgentFeedback,
    AgentVersion,
    ChatSession,
    Message,
    Preset,
)
from ..schemas import AgentFeedbackIn, PublicChatIn, PublicChatOut

router = APIRouter(prefix="/api/public", tags=["agent-public"])
logger = logging.getLogger(__name__)

OWNER_PREFIX = "published:"


def _bearer_token(request: Request) -> str:
    auth = request.headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return (
        request.query_params.get("token")
        or request.headers.get("X-Widget-Token")
        or ""
    )


def _origin_of(value: str) -> str:
    text = (value or "").strip().rstrip("/")
    if not text:
        return ""
    if "://" not in text:
        text = f"https://{text}"
    try:
        from urllib.parse import urlparse

        parsed = urlparse(text)
        return f"{parsed.scheme}://{parsed.netloc}".lower() if parsed.netloc else ""
    except ValueError:
        return ""


def _check_origin(request: Request, row: AgentDeployment) -> None:
    """白名单校验：仅在白名单非空且请求能提供来源时执行。"""
    allowed = [item.lower().rstrip("/") for item in (row.allowed_origins or [])]
    if not allowed:
        return
    candidate = _origin_of(
        request.query_params.get("origin")
        or request.headers.get("origin")
        or request.headers.get("referer")
        or ""
    )
    if not candidate:
        # 服务端调用（curl / 后端服务）没有来源头，凭证本身即授权
        return
    if candidate not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"来源 {candidate} 不在该智能体的域名白名单中",
        )


# 进程内滑动窗口限流：key=(agent_id, ip)，仅统计最近 60 秒
_RATE_BUCKETS: dict[tuple[str, str], deque[float]] = {}


def _client_ip(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def _check_rate_limit(request: Request, row: AgentDeployment) -> None:
    limit = int(row.rate_limit_per_minute or 0)
    if limit <= 0:
        return
    key = (row.agent_id, _client_ip(request))
    now = time.monotonic()
    bucket = _RATE_BUCKETS.setdefault(key, deque())
    while bucket and now - bucket[0] >= 60:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"请求过于频繁，每分钟最多 {limit} 次",
            headers={"Retry-After": "60"},
        )
    bucket.append(now)


def _session_tokens(db: Session, session_id: str) -> int:
    """同步运行结束后从落库的助手消息读取本轮 token 总量。"""
    row = (
        db.query(Message)
        .filter(Message.session_id == session_id, Message.role == "assistant")
        .order_by(Message.created_at.desc())
        .first()
    )
    return int(row.total_tokens or 0) if row is not None else 0


def _resolve(
    db: Session, agent_id: str, request: Request
) -> tuple[AgentDeployment, str]:
    row = (
        db.query(AgentDeployment)
        .filter(AgentDeployment.agent_id == agent_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="智能体不存在或已下线")
    if not row.enabled:
        raise HTTPException(status_code=403, detail="该智能体已停用")
    # 优先使用显式 token（Widget iframe / 脚本），再回退 Authorization；
    # 同一请求可能同时携带平台登录态与智能体凭证，只认匹配到的那一个。
    candidates = [
        request.query_params.get("token"),
        request.headers.get("X-Widget-Token"),
        _bearer_token(request),
    ]
    seen: set[str] = set()
    channel = ""
    for token in candidates:
        token = (token or "").strip()
        if not token or token in seen:
            continue
        seen.add(token)
        if secrets.compare_digest(token, row.api_key):
            channel = "api"
            break
        if secrets.compare_digest(token, row.widget_token):
            channel = "widget"
            break
    if not channel:
        raise HTTPException(status_code=401, detail="凭证无效或已被吊销")
    _check_origin(request, row)
    return row, channel


def _record_call(
    agent_id: str,
    session_id: str,
    channel: str,
    latency_ms: int,
    status: str,
    tokens: int = 0,
    question: str = "",
) -> None:
    try:
        with SessionLocal() as db:
            row = (
                db.query(AgentDeployment)
                .filter(AgentDeployment.agent_id == agent_id)
                .first()
            )
            if row is not None:
                row.call_count += 1
                if status == "ok":
                    row.message_count += 1
                row.last_used_at = datetime.now(UTC)
            db.add(
                AgentCallLog(
                    agent_id=agent_id,
                    session_id=session_id,
                    channel=channel,
                    latency_ms=latency_ms,
                    tokens=tokens,
                    question=question[:500],
                    status=status,
                )
            )
            db.commit()
    except Exception:  # noqa: BLE001 - 统计失败不得影响对话
        logger.warning("[agent-public] 调用统计落库失败", exc_info=True)


def _session_for(
    db: Session,
    row: AgentDeployment,
    message: str,
    session_id: str | None,
    preset_id: str | None = None,
) -> ChatSession:
    owner = f"{OWNER_PREFIX}{row.agent_id}"
    if session_id:
        session = db.get(ChatSession, session_id)
        if session is None or session.user_id != owner:
            raise HTTPException(status_code=404, detail="会话不存在或不属于该智能体")
        return session
    session = ChatSession(
        title=message.strip()[:30] or "新会话",
        user_id=owner,
        preset_id=preset_id or row.preset_id,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def _pick_preset(db: Session, row: AgentDeployment, has_session: bool) -> str:
    """灰度路由：仅新会话按比例命中灰度版本，已有会话保持原预设。"""
    if (
        has_session
        or not row.canary_version_id
        or int(row.canary_percent or 0) <= 0
    ):
        return row.preset_id
    version = db.get(AgentVersion, row.canary_version_id)
    if version is None or not version.runtime_preset_id:
        return row.preset_id
    if random.randint(1, 100) <= int(row.canary_percent):
        return version.runtime_preset_id
    return row.preset_id


def _context_for(
    db: Session,
    row: AgentDeployment,
    session: ChatSession,
    message: str,
    token: str = "",
) -> Any:
    ctx = build_runtime_context(db, session, text=message)
    # 对外智能体默认 Agent 模式（可调用已绑定的 MCP/插件工具）；
    # 权限按发布配置生效，默认工作区写入，允许生成文档但拦截高危操作
    ctx.mode = "agent"
    ctx.access_mode = row.access_mode or "workspace"
    ctx.public_agent_id = row.agent_id
    ctx.public_agent_token = token
    ctx.thinking = False
    # 智能体级别联网开关：开启后允许联网搜索与终端出网
    ctx.web_search = bool(row.web_search)
    return ctx


_WORKSPACE_DOWNLOAD = re.compile(
    r"/api/workspace/sessions/([A-Za-z0-9]+)/download\?path=([^\s)\]\"'>]+)"
)


def _publicize_workspace_links(content: str, agent_id: str, token: str) -> str:
    """把模型复述的内部下载链接改写为携带智能体凭证的公开链接。"""
    if not content or not agent_id or not token:
        return content
    token_q = quote(token, safe="")
    return _WORKSPACE_DOWNLOAD.sub(
        lambda m: (
            f"/api/public/agents/{agent_id}/workspace/{m.group(1)}/download"
            f"?token={token_q}&path={m.group(2)}"
        ),
        content,
    )


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/agents/{agent_id}/config")
def public_config(
    agent_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """悬浮助手启动配置（外观 + 名称）；凭证校验与域名白名单同时生效。"""
    row, _channel = _resolve(db, agent_id, request)
    appearance = dict(agent_factory.DEFAULT_APPEARANCE)
    appearance.update(row.appearance or {})
    config = {
        "agent_id": row.agent_id,
        "name": row.name,
        "description": row.description,
        "appearance": appearance,
    }
    preset = db.get(Preset, row.preset_id)
    if preset is not None:
        config["preset_name"] = preset.name
    return config


@router.post("/agents/{agent_id}/chat", response_model=PublicChatOut)
async def public_chat(
    agent_id: str,
    body: PublicChatIn,
    request: Request,
    db: Session = Depends(get_db),
) -> PublicChatOut | StreamingResponse:
    """外部调用入口：stream=false 返回完整回答；stream=true 返回 SSE 增量。"""
    row, channel = _resolve(db, agent_id, request)
    _check_rate_limit(request, row)
    message = body.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="消息不能为空")
    question = message
    # 个性化：把调用方用户信息放入本轮上下文，模型可据此称呼用户
    identity: list[str] = []
    if body.user_name:
        identity.append(f"姓名={body.user_name.strip()[:64]}")
    if body.user_id:
        identity.append(f"用户ID={body.user_id.strip()[:64]}")
    if identity:
        message = f"（调用方用户：{'，'.join(identity)}）\n{message}"
    session = _session_for(
        db,
        row,
        message,
        body.session_id,
        preset_id=_pick_preset(db, row, bool(body.session_id)),
    )
    started = time.perf_counter()

    db.add(
        Message(
            session_id=session.id,
            role="user",
            content_blocks=[{"type": "text", "text": message}],
        )
    )
    db.commit()
    request_token = _bearer_token(request)
    context = _context_for(db, row, session, message, request_token)
    # 对外调用没有平台登录态：让工具产物下载链接携带本智能体凭证
    workspace_tools.set_public_download(row.agent_id, request_token)
    blocks = [{"type": "text", "text": message}]

    if body.stream:
        run_id = await run_manager.start_run(SessionLocal, session.id, blocks, context)
        return StreamingResponse(
            _stream_events(
                run_id,
                session.id,
                row.agent_id,
                channel,
                started,
                question,
                request_token,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Access-Control-Allow-Origin": "*",
            },
        )

    try:
        result = await run_manager.run_to_completion(
            SessionLocal, session.id, blocks, context
        )
        workspace_tools.clear_public_download()
    except Exception as exc:  # noqa: BLE001 - 外部调用需要稳定的错误契约
        workspace_tools.clear_public_download()
        logger.exception("[agent-public] 智能体运行异常")
        _record_call(
            row.agent_id,
            session.id,
            channel,
            int((time.perf_counter() - started) * 1000),
            "error",
            question=question,
        )
        raise HTTPException(status_code=502, detail="智能体运行失败，请稍后重试") from exc
    latency = int((time.perf_counter() - started) * 1000)
    if result is None:
        _record_call(
            row.agent_id, session.id, channel, latency, "error", question=question
        )
        raise HTTPException(status_code=502, detail="运行未产生结果，请稍后重试")
    ok = result.finish_reason != "error"
    tokens = _session_tokens(db, session.id)
    _record_call(
        row.agent_id,
        session.id,
        channel,
        latency,
        "ok" if ok else "error",
        tokens=tokens,
        question=question,
    )
    if not ok:
        raise HTTPException(
            status_code=502, detail=result.final_response or "模型运行失败"
        )
    return PublicChatOut(
        session_id=session.id,
        content=_publicize_workspace_links(
            result.final_response, row.agent_id, request_token
        ),
        finish_reason=result.finish_reason,
        duration_ms=latency,
    )


async def _stream_events(
    run_id: str,
    session_id: str,
    agent_id: str,
    channel: str,
    started: float,
    question: str = "",
    request_token: str = "",
):
    """把内部轨迹事件裁剪成 Widget/脚本可消费的增量协议。"""
    try:
        queue, backlog, done = run_manager.subscribe(run_id)
    except KeyError:
        yield _sse("error", {"message": "运行不存在或已结束"})
        return

    content_parts: list[str] = []
    finished = False
    status = "ok"
    tokens = 0

    def render(event: dict[str, Any]) -> list[str]:
        nonlocal finished, status, tokens
        etype = event.get("event_type")
        data = event.get("payload") or {}
        if etype == "message/delta":
            text = str(data.get("text") or "")
            if not text:
                return []
            content_parts.append(text)
            return [_sse("delta", {"text": text})]
        if etype == "error":
            status = "error"
            return [
                _sse(
                    "error",
                    {
                        "message": data.get("message") or "运行失败",
                        "detail": data.get("detail") or "",
                        "hint": data.get("hint") or "",
                    },
                )
            ]
        if etype == "run/end":
            finished = True
            usage = data.get("usage") or {}
            tokens = int(usage.get("total_tokens") or 0) or tokens
            reason = data.get("finish_reason")
            if reason == "error":
                status = "error"
            return [
                _sse(
                    "done",
                    {
                        "session_id": session_id,
                        "content": _publicize_workspace_links(
                            data.get("final_response") or "".join(content_parts),
                            agent_id,
                            request_token,
                        ),
                        "finish_reason": reason,
                        "duration_ms": data.get("duration_ms") or 0,
                    },
                )
            ]
        return []

    try:
        yield _sse("start", {"session_id": session_id, "run_id": run_id})
        for event in backlog:
            for chunk in render(event):
                yield chunk
            if finished:
                break
        if not done and not finished:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    if run_manager.is_done(run_id):
                        break
                    yield ": keepalive\n\n"
                    continue
                for chunk in render(event):
                    yield chunk
                if finished:
                    break
    finally:
        workspace_tools.clear_public_download()
        run_manager.unsubscribe(run_id, queue)
        _record_call(
            agent_id,
            session_id,
            channel,
            int((time.perf_counter() - started) * 1000),
            status,
            tokens=tokens,
            question=question,
        )


@router.get("/agents/{agent_id}/workspace/{session_id}/download")
def public_workspace_download(
    agent_id: str,
    session_id: str,
    request: Request,
    path: str = Query(..., description="相对该会话工作区的文件路径"),
    db: Session = Depends(get_db),
) -> FileResponse:
    """对外智能体产物下载：凭证 + 会话归属双重校验，避免任意读取工作区。"""
    row, _channel = _resolve(db, agent_id, request)
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != f"{OWNER_PREFIX}{row.agent_id}":
        raise HTTPException(status_code=404, detail="文件不存在或会话不属于该智能体")
    try:
        _root, target = workspace_tools.resolve_member(
            session_id, path, session.workspace_dir
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"文件不存在：{path}")
    return FileResponse(target, filename=target.name)


@router.post("/agents/{agent_id}/feedback")
def public_feedback(
    agent_id: str,
    body: AgentFeedbackIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    """Widget 点赞/点踩：同一会话同一条消息仅保留最新反馈。"""
    row, _channel = _resolve(db, agent_id, request)
    if body.rating not in (1, -1):
        raise HTTPException(status_code=400, detail="rating 仅支持 1 或 -1")
    existing = None
    if body.session_id:
        existing = (
            db.query(AgentFeedback)
            .filter(
                AgentFeedback.agent_id == row.agent_id,
                AgentFeedback.session_id == body.session_id,
                AgentFeedback.message_id == body.message_id,
            )
            .first()
        )
    if existing is not None:
        existing.rating = body.rating
        existing.reason = body.reason
    else:
        db.add(
            AgentFeedback(
                agent_id=row.agent_id,
                session_id=body.session_id,
                message_id=body.message_id,
                rating=body.rating,
                reason=body.reason,
            )
        )
    db.commit()
    return {"ok": True}
