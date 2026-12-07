"""聊天 API：发起 run（文字/图片/附件）+ SSE 流式轨迹。

前后端角色边界：前端只提交输入并消费 SSE；dsh 运行时、MCP 桥、
轨迹持久化全部在后端完成。

SSE 两种格式：
- 默认 native：原样推送内部事件（run/start、message/delta …）；
- ?format=aiops：映射为外部运维平台契约（plan/reasoning/content/
  tool_start/tool_result/evidence/done）。
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..core import dsh_runtime
from ..core import memory_service
from ..core.agent_team import (
    agent_teams_plugin_enabled,
    get_agent_team_config,
    should_activate_team,
)
from ..core.aiops_events import AIOpsEventMapper
from ..core.attachments import process_uploads
from ..core.code_runner import run_snippet
from ..core.mcp_bridge import bridge_token
from ..core.rbac import has_permission
from ..core.run_manager import TERMINAL_EVENTS, run_manager
from ..core.runtime_context import build_runtime_context, resolve_deepseek_search_key
from ..core.security import assert_session, require_auth
from ..core.user_ask import create_ask, submit_answer, wait_for_answer
from ..core.web_search import config_brief, get_config
from ..core.workspace_tools import session_root
from ..database import SessionLocal, get_db
from ..models import ChatSession, Message, ModelConfig, Plugin, Preset
from ..schemas import (
    AskAnswerIn,
    AskCreateIn,
    RunCodeIn,
    RunOut,
    WebSearchStateIn,
    WebSearchStatusOut,
)

router = APIRouter(prefix="/api/chat", tags=["chat"])
# 桥接子进程专用路由：不走用户登录态，改由每次启动生成的一次性凭证校验
internal_router = APIRouter(prefix="/api/chat/internal", tags=["chat-internal"])
logger = logging.getLogger(__name__)

WEB_SEARCH_PLUGIN_KEY = "dsh-web-search"


def _web_search_plugin_enabled(db: Session) -> bool:
    plugin = db.query(Plugin).filter(Plugin.key == WEB_SEARCH_PLUGIN_KEY).first()
    return bool(plugin and plugin.enabled)


def _web_search_status(db: Session, username: str) -> WebSearchStatusOut:
    """联网搜索开关状态：内置搜索能力 + 插件启停 + 用户管理权限。"""
    plugin_enabled = _web_search_plugin_enabled(db)
    cfg = get_config(db)
    brief = config_brief(cfg)
    # 内置搜索只有「版本支持 + 有搜索凭据」才算可用：
    # 非 DeepSeek 模型走 DeepSeek Search API，缺 Key 时 dsh 会直接撤下 web_search，
    # 若这里仍报 available，用户只会看到「工具未注册」这种误导性结果。
    active = db.query(ModelConfig).filter(ModelConfig.is_active.is_(True)).first()
    params = (
        dsh_runtime.ModelParams(
            provider=active.provider,
            model=active.model,
            base_url=active.base_url,
            api_key=active.api_key,
        )
        if active is not None
        else dsh_runtime.ModelParams()
    )
    search_key = resolve_deepseek_search_key(db, params)
    probe = dsh_runtime.RuntimeContext(model_params=params, deepseek_search_key=search_key)
    builtin = dsh_runtime.builtin_web_search_ready(probe)
    # 是否「具备开启条件」只看后端是否配置完整，不看当前启用状态：
    # 否则关闭一次后 available 变 false，开关就再也点不开了。
    platform_ready = bool(brief["configured"])
    available = builtin or platform_ready
    if builtin:
        provider = "builtin"
        provider_label = "内置联网搜索（DeepSeek 服务端搜索 / Search API 自动）"
        configured = True
        max_results = 10
    else:
        provider = cfg.provider
        provider_label = brief["provider_label"]
        configured = brief["configured"]
        max_results = cfg.max_results
        if not available:
            provider_label = "未配置搜索凭据：缺少 DeepSeek API Key，平台搜索引擎也未启用"
    return WebSearchStatusOut(
        # 开关状态与插件启停保持一致
        enabled=bool(available and plugin_enabled),
        available=available,
        plugin_enabled=plugin_enabled,
        can_control=has_permission(db, username, "plugins.manage"),
        provider=provider,
        provider_label=provider_label,
        configured=configured,
        max_results=max_results,
    )


@router.get("/web-search/status", response_model=WebSearchStatusOut)
def web_search_status(
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> WebSearchStatusOut:
    """输入框「联网搜索」开关的可用状态。

    优先使用 dsh 内置联网搜索（dsh >= 0.2.2-rc.5 且 SDK 运行时可用）：
    开关直接控制内置 web_search / web_fetch，DeepSeek 模型走服务端搜索
    （免费不按次收费），其他模型走 DeepSeek Search API；
    内置不可用时回退到平台自研搜索引擎配置。
    开关状态同时与「联网搜索」插件（dsh-web-search）的启停双向同步。
    """
    return _web_search_status(db, username)


@router.put("/web-search/state", response_model=WebSearchStatusOut)
def set_web_search_state(
    payload: WebSearchStateIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> WebSearchStatusOut:
    """对话开关 → 同步启停「联网搜索」插件与平台搜索引擎（需插件管理权限）。"""
    if not has_permission(db, username, "plugins.manage"):
        raise HTTPException(status_code=403, detail="没有插件管理权限，无法同步联网搜索状态")
    plugin = db.query(Plugin).filter(Plugin.key == WEB_SEARCH_PLUGIN_KEY).first()
    if plugin is None:
        raise HTTPException(status_code=404, detail="联网搜索插件未安装")
    plugin.enabled = payload.enabled
    # 内置搜索不可用时会回退到平台搜索引擎；设置页入口已下线，
    # 这里让同一个开关同时控制平台引擎，避免出现「插件已开启但仍提示未开启」。
    cfg = get_config(db)
    cfg.enabled = payload.enabled
    db.commit()
    db.refresh(plugin)
    return _web_search_status(db, username)


@router.post("/sessions/{session_id}/runs", response_model=RunOut, status_code=201)
async def start_run(
    session_id: str,
    text: str = Form(""),
    thinking: bool = Form(True),
    access_mode: str = Form("workspace"),
    mode: str = Form("agent"),
    team: bool = Form(False),
    # 聊天输入框「联网搜索」开关：开启后本轮先检索并注入实时结果
    web_search: bool = Form(False),
    # 模式切换后重跑：沿用上一条用户消息，不重复落库
    skip_user_message: bool = Form(False),
    # 用户已选择继续用 Chat：本轮跳过写任务识别，直接回答
    skip_mode_guard: bool = Form(False),
    images: list[UploadFile] | None = File(None),
    attachments: list[UploadFile] | None = File(None),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> RunOut:
    session = assert_session(db, session_id, username)

    # Agent 模式属于独立平台能力：未开通 chat.agent 的账号只能使用 Chat 纯对话
    if mode == "agent" and not has_permission(db, username, "chat.agent"):
        raise HTTPException(
            status_code=403,
            detail="权限不足：当前账号未开通 Agent 模式（chat.agent），请联系管理员分配角色",
        )
    if mode not in ("chat", "agent"):
        raise HTTPException(status_code=400, detail="未知的助手模式")
    if access_mode not in ("readonly", "workspace", "full"):
        raise HTTPException(status_code=400, detail="未知的权限预设")

    try:
        runtime_blocks, message_blocks = await process_uploads(
            session_id, text, images or [], attachments or []
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # 用户消息落库；首条消息自动命名会话。skip_user_message 用于切换模式后重跑同一问题
    user_message: Message | None = None
    if not skip_user_message:
        user_message = Message(
            session_id=session_id, role="user", content_blocks=message_blocks
        )
        db.add(user_message)
        if session.title == "新会话" and text.strip():
            session.title = text.strip()[:30]
        db.commit()
        db.refresh(user_message)

    # 多 Agent 协作判定必须在构建上下文前完成：团队共享记忆只在团队运行时参与
    # 检索/写入，否则 build_runtime_context 会因 team_id 为空而漏掉团队记忆。
    # 这里与 run_manager 使用同一套判定（显式开关 / /team 前缀 / always 触发）。
    team_mode = False
    if mode != "chat":
        try:
            team_mode = bool(
                should_activate_team(get_agent_team_config(db), text, forced=bool(team))[0]
            ) and agent_teams_plugin_enabled(db)
        except Exception:  # noqa: BLE001 - 判定失败按普通会话处理
            logger.debug("团队模式判定失败，按普通会话处理", exc_info=True)
    context = build_runtime_context(
        db,
        session,
        text=text,
        has_images=any(isinstance(b, dict) and b.get("type") == "image" for b in runtime_blocks),
        team_id="default" if team_mode else None,
    )
    # 记忆检索发生在 build_runtime_context 内，这里保持一致，供后续提取任务归属
    context.team_id = "default" if team_mode else None
    # 思考模式由本次请求决定（前端输入框开关）
    context.thinking = thinking
    # 权限预设由本次请求决定，运行时据此拦截写/高危工具
    context.access_mode = access_mode
    # 助手模式：chat 纯对话（不下发任何工具）/ agent 可规划并调用工具
    context.mode = mode
    context.skip_mode_guard = skip_mode_guard
    # 联网搜索按条生效：Chat / Agent 模式都可开启；插件停用时一律不检索
    context.web_search = bool(web_search and _web_search_plugin_enabled(db))
    # 内置工具接管搜索时，撤下平台 web 插件的同名工具，避免模型选错通道
    dsh_runtime.strip_platform_web_plugin_tools(context)
    run_id = await run_manager.start_run(
        SessionLocal, session_id, runtime_blocks, context, team=team
    )
    # 检索日志回填 run_id，便于 Memory Center 检索调试按运行追溯
    try:
        log_id = (context.memory_debug or {}).get("log_id")
        if log_id:
            memory_service.attach_retrieval_run(db, log_id, run_id)
    except Exception:  # noqa: BLE001 - 日志回填失败不影响对话
        logger.debug("记忆检索日志回填 run_id 失败", exc_info=True)

    # 异步记忆提取：规则 + LLM 辅助，不阻塞本轮 SSE；失败自动重试/降级
    if user_message is not None and text.strip():
        try:
            from ..core import memory_extractor

            memory_extractor.queue_extraction(
                db,
                user_id=session.user_id or username,
                text=text,
                session_id=session_id,
                run_id=run_id,
                message_id=user_message.id,
                model_config_id=context.model_config_id,
                agent_id=context.agent_id,
                team_id=context.team_id,
            )
        except Exception:  # noqa: BLE001 - 记忆是增强能力，绝不能阻断正常对话
            logger.exception("记忆异步提取投递失败，已跳过")
    return RunOut(run_id=run_id, session_id=session_id)


@router.post("/asks/{ask_id}/answer", status_code=200)
def answer_ask(
    ask_id: str,
    body: AskAnswerIn,
    username: str = Depends(require_auth),
) -> dict[str, bool]:
    """回答 agent 通过 ask_user 工具发起的提问（如「新建文件叫什么」）。"""
    if not submit_answer(ask_id, body.answer):
        raise HTTPException(status_code=404, detail="提问不存在、已回答或已超时")
    return {"ok": True}


@internal_router.post("/ask", status_code=200)
async def internal_ask(
    body: AskCreateIn, x_bridge_token: str = Header("", alias="X-Bridge-Token")
) -> dict[str, Any]:
    """MCP 桥接子进程发起提问（SDK 模式下 ask_user 工具的落点）。

    把提问卡片推送到该会话正在执行的前端并等待回答；仅持有本进程一次性凭证
    的桥接子进程可调用，且必须命中正在执行的 run。
    """
    if not secrets.compare_digest(x_bridge_token, bridge_token()):
        raise HTTPException(status_code=403, detail="桥接凭证无效")
    state = run_manager.active_run_for(body.session_id)
    question = body.question.strip()
    if state is None or state.emit is None:
        raise HTTPException(status_code=409, detail="当前会话没有正在执行的运行")
    if not question:
        raise HTTPException(status_code=400, detail="question 不能为空")

    ask_id, _future = create_ask()
    state.emit(
        "user/ask",
        {
            "ask_id": ask_id,
            "question": question,
            "title": body.title.strip(),
            "placeholder": body.placeholder.strip(),
            "suggestions": [s.strip() for s in body.suggestions if s.strip()][:6],
        },
    )
    answer = await wait_for_answer(ask_id)
    if answer is None:
        state.emit("user/ask/timeout", {"ask_id": ask_id})
        return {"answer": "", "timed_out": True}
    state.emit("user/ask/answered", {"ask_id": ask_id, "answer": answer})
    return {"answer": answer, "timed_out": False}


@router.get("/active-runs")
def list_active_runs(
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """当前用户可见的正在执行的会话列表，供侧边栏显示「推理中」。

    只读取进程内运行态，不查消息表；前端按几秒间隔轮询即可，开销极低。
    """
    items: list[dict[str, Any]] = []
    for state in run_manager.active_runs():
        try:
            assert_session(db, state.session_id, username)
        except HTTPException:
            continue
        items.append(
            {
                "session_id": state.session_id,
                "run_id": state.run_id,
                "started_at": state.started_at,
            }
        )
    return {"sessions": items}


@router.post("/sessions/{session_id}/run-code")
async def run_code(
    session_id: str,
    body: RunCodeIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """运行聊天消息里的代码块（仅「编程模式」会话可用）。

    代码在会话工作区目录内以临时脚本方式执行，结束后删除脚本文件；
    结果返回退出码、stdout、stderr 与耗时，由前端内联展示。
    """
    session = assert_session(db, session_id, username)
    preset = db.get(Preset, session.preset_id) if session.preset_id else None
    if preset is None:
        preset = db.query(Preset).filter(Preset.is_active.is_(True)).first()
    if preset is None or preset.mode != "coding":
        raise HTTPException(
            status_code=403,
            detail="代码运行仅在「编程模式」会话中可用，请先在顶部切换到编程模式预设。",
        )
    try:
        root = session_root(session.id, session.workspace_dir)
        return await asyncio.to_thread(run_snippet, body.code, body.language, root, body.timeout)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/sessions/{session_id}/active-run")
def get_active_run(
    session_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """查询会话中正在执行的 run，前端刷新/切页后可据此重新订阅 SSE。

    同时返回本轮真实开始时间（epoch 秒），避免刷新后「回复中」计时从 0 重新开始。
    """
    assert_session(db, session_id, username)
    state = run_manager.active_run_for(session_id)
    return {
        "run_id": state.run_id if state else None,
        "started_at": state.started_at if state else None,
    }


@router.post("/sessions/{session_id}/runs/{run_id}/cancel")
async def cancel_run(
    session_id: str,
    run_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """取消运行中的 run（前端点击「停止生成」按钮触发）。

    直接取消后台任务，模型请求/工具阻塞期间也能立即停止；
    返回前最多等待 1 秒让后台把中断前的部分回复落库，前端随后刷新即可看到一致结果。
    """
    assert_session(db, session_id, username)
    # run 必须属于该会话：避免切换会话后携带旧 run_id 误停其他会话的运行
    triggered = run_manager.cancel_run(run_id, session_id)
    if triggered:
        for _ in range(50):
            if run_manager.is_done(run_id):
                break
            await asyncio.sleep(0.02)
    return {"ok": triggered, "run_id": run_id}


@router.get("/sessions/{session_id}/runs/{run_id}/stream")
async def stream_run(
    session_id: str,
    run_id: str,
    format: str = Query("native"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """SSE 订阅 run 的轨迹事件；迟到连接先补齐已缓冲事件。"""
    assert_session(db, session_id, username)
    try:
        queue, backlog, done = run_manager.subscribe(run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="run 不存在或已过期") from None

    use_aiops = format == "aiops"

    def render(event: dict, mapper: AIOpsEventMapper | None) -> list[str]:
        if mapper is None:
            return [_sse(event)]
        return [
            _sse_named(item["event"], item["data"])
            for item in mapper.map(event)
        ]

    async def event_source():
        mapper = AIOpsEventMapper() if use_aiops else None
        finished = False
        try:
            for event in backlog:
                for chunk in render(event, mapper):
                    yield chunk
                if event["event_type"] in TERMINAL_EVENTS:
                    finished = True
            if not done and not finished:
                while True:
                    try:
                        # 15s 无事件时发送注释行保活，避免长耗时工具/推理期间连接被重置
                        event = await asyncio.wait_for(queue.get(), timeout=15)
                    except TimeoutError:
                        # 运行已结束但没收到终态事件（如任务异常退出）：主动收尾，避免连接挂死
                        if run_manager.is_done(run_id):
                            break
                        yield ": keepalive\n\n"
                        continue
                    for chunk in render(event, mapper):
                        yield chunk
                    if event["event_type"] in TERMINAL_EVENTS:
                        break
        finally:
            run_manager.unsubscribe(run_id, queue)

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _sse_named(name: str, data: dict) -> str:
    """运维契约：同时写 event 名与 data，兼容标准 EventSource。"""
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
