"""多轮任务连续性回归测试（真实流式路径 + 结构化任务上下文）。

覆盖：
1. 连续追问继承上一轮任务与查询条件
2. 重复相同工具调用被机制层复用（文件已删除仍能返回历史结果）
3. 用户要求最新数据时关闭复用并真实重新执行
4. 新任务不继承旧任务上下文
5. 会话隔离：不同会话不共享任务上下文与工具结果
6. 工具失败在下一轮被识别为失败步骤
7. 歧义请求（如「从节点开始」）标记为需要先澄清
8. SDK 桥接清单带入复用开关（机制层去重的前提）
9. 多 Agent 轨迹（agent/tool）参与任务上下文还原
10. 上下文轨迹事件（context/task）可供前端/测试白盒核对
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

FAKE_PORT = 18121
FAKE_BASE = f"http://127.0.0.1:{FAKE_PORT}/v1"
captured_requests: list[dict] = []

fake_app = FastAPI()


@fake_app.get("/v1/models")
def models() -> dict:
    return {"object": "list", "data": [{"id": "ctx-probe-model", "object": "model"}]}


def _last_user(body: dict) -> str:
    for message in reversed(body.get("messages") or []):
        if message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


def _tool_path(text: str) -> str:
    lowered = text.lower()
    if "缺失文件" in text:
        return "missing-ctx.txt"
    if "再取一次" in text or "重新" in text:
        return "cpu-24h.json"
    if "cpu" in lowered or "峰值" in text:
        return "cpu-24h.json"
    if "读文件" in text:
        return "doc-a.txt"
    return ""


@fake_app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    captured_requests.append(body)
    has_tool = any(m.get("role") == "tool" for m in body.get("messages") or [])
    text = _last_user(body)
    path = _tool_path(text)

    def gen():
        if path and not has_tool:
            args = json.dumps({"path": path}, ensure_ascii=False)
            chunk = {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_ctx",
                                    "type": "function",
                                    "function": {"name": "fs__read_file", "arguments": args},
                                }
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            }
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'choices': [{'delta': {}, 'finish_reason': 'tool_calls'}]})}\n\n"
            yield "data: [DONE]\n\n"
            return

        system = ""
        for message in body.get("messages") or []:
            if message.get("role") == "system":
                system = str(message.get("content") or "")
                break
        ctx_flag = "CTX=1" if "本会话任务上下文" in system else "CTX=0"
        clarify_flag = "CLARIFY=1" if "必须先澄清" in system else "CLARIFY=0"
        fail_flag = "FAILCTX=1" if "上一轮失败的步骤" in system else "FAILCTX=0"
        for piece in ["完成。", ctx_flag, clarify_flag, fail_flag]:
            yield f"data: {json.dumps({'choices': [{'delta': {'content': piece}}]})}\n\n"
        yield f"data: {json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@pytest.fixture(scope="module")
def fake_llm():
    server = uvicorn.Server(
        uvicorn.Config(fake_app, host="127.0.0.1", port=FAKE_PORT, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.5)
    yield FAKE_BASE
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture()
def model_cfg(client, fake_llm):
    cfg = client.post(
        "/api/models",
        json={
            "name": "ctx-probe",
            "provider": "custom",
            "model": "ctx-probe-model",
            "base_url": fake_llm,
            "api_key": "sk-fake",
        },
    ).json()
    client.post(f"/api/models/{cfg['id']}/activate")
    yield cfg
    client.delete(f"/api/models/{cfg['id']}")
    default = next(m for m in client.get("/api/models").json() if m["name"] == "default")
    client.post(f"/api/models/{default['id']}/activate")


def _token(client) -> str:
    return client.headers["Authorization"].split()[1]


def _stream(client, session_id: str, run_id: str) -> list[dict]:
    events: list[dict] = []
    with client.stream(
        "GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream?token={_token(client)}"
    ) as resp:
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            events.append(event)
            if event["event_type"] in ("run/end", "error"):
                break
    return events


def _run(client, session_id: str, text: str) -> list[dict]:
    captured_requests.clear()
    run = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": text}).json()
    return _stream(client, session_id, run["run_id"])


def _ctx_event(events: list[dict]) -> dict:
    rows = [e["payload"] for e in events if e["event_type"] == "context/task"]
    assert rows, "缺少 context/task 白盒事件"
    return rows[-1]


def _last_system() -> str:
    body = captured_requests[-1]
    return next(str(m.get("content") or "") for m in body["messages"] if m.get("role") == "system")


def _workspace_file(name: str, content: str):
    from app.config import settings

    path = Path(settings.workspace) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _tool_results(events: list[dict]) -> list[dict]:
    return [e["payload"] for e in events if e["event_type"] == "tool/result"]


def test_continuation_reuses_previous_data(client, model_cfg):
    """场景 1/2/4：追加要求继承任务；相同工具+参数复用，不重复执行。"""
    path = _workspace_file("cpu-24h.json", "CPU_PEAK=88%\nNODE=node-1\n")
    session_id = client.post("/api/sessions", json={"title": "连续追问"}).json()["id"]

    first = _run(client, session_id, "帮我查一下过去24小时的CPU使用率峰值")
    results = _tool_results(first)
    assert results and results[-1]["is_error"] is False
    assert "CPU_PEAK=88%" in results[-1]["content"]
    first_ctx = _ctx_event(first)
    assert first_ctx["intent"] == "new_task"

    # 删除文件：若第二轮真实执行工具会失败，从而证明复用发生在机制层
    path.unlink()

    second = _run(client, session_id, "同样条件再取一次，逐节点展开这份报告")
    second_ctx = _ctx_event(second)
    assert second_ctx["intent"] in ("modify", "continue", "supplement")
    assert second_ctx["reuse_tool_results"] is True
    assert second_ctx["task_steps"] >= 1

    system = _last_system()
    assert "本会话任务上下文" in system
    assert "24h" in system and "cpu" in system.lower()
    assert "missing" not in system.lower()

    results = _tool_results(second)
    assert results, "第二轮未发起工具调用，无法验证复用"
    assert results[-1]["is_error"] is False, results[-1]["content"]
    assert "CPU_PEAK=88%" in results[-1]["content"]
    assert "已直接复用" in results[-1]["content"]


def test_ambiguity_requires_clarification(client, model_cfg):
    """场景 9：歧义修改要求先澄清，不擅自读取一批数据。"""
    _workspace_file("cpu-24h.json", "CPU_PEAK=77%")
    session_id = client.post("/api/sessions", json={"title": "歧义澄清"}).json()["id"]
    _run(client, session_id, "帮我查一下过去24小时的CPU使用率峰值")

    events = _run(client, session_id, "这份报告，从节点开始的。")
    ctx = _ctx_event(events)
    assert ctx["needs_clarify"] is True
    assert ctx["intent"] in ("modify", "supplement", "continue")
    assert "必须先澄清" in _last_system()


def test_fresh_data_bypasses_reuse(client, model_cfg):
    """场景 5：用户要求最新数据时必须重新执行，不复用旧结果。"""
    path = _workspace_file("cpu-24h.json", "CPU_PEAK=66%")
    session_id = client.post("/api/sessions", json={"title": "实时数据"}).json()["id"]
    _run(client, session_id, "帮我查一下过去24小时的CPU使用率峰值")
    path.unlink()

    events = _run(client, session_id, "重新查询最新数据：过去24小时CPU峰值")
    ctx = _ctx_event(events)
    assert ctx["reuse_tool_results"] is False
    results = _tool_results(events)
    assert results and results[-1]["is_error"] is True
    assert "已直接复用" not in results[-1]["content"]


def test_new_task_does_not_inherit(client, model_cfg):
    """场景 6：明确的新任务不继承旧任务上下文。"""
    _workspace_file("cpu-24h.json", "CPU_PEAK=55%")
    session_id = client.post("/api/sessions", json={"title": "新任务"}).json()["id"]
    _run(client, session_id, "帮我查一下过去24小时的CPU使用率峰值")

    events = _run(client, session_id, "新任务：写一个 Python 冒泡排序示例")
    ctx = _ctx_event(events)
    assert ctx["intent"] == "new_task"
    assert ctx["reuse_tool_results"] is False
    assert "本会话任务上下文" not in _last_system()


def test_session_isolation(client, model_cfg):
    """场景 7：不同会话任务上下文与工具结果不串用。"""
    path = _workspace_file("cpu-24h.json", "CPU_PEAK=44%")
    session_a = client.post("/api/sessions", json={"title": "隔离A"}).json()["id"]
    session_b = client.post("/api/sessions", json={"title": "隔离B"}).json()["id"]

    _run(client, session_a, "帮我查一下过去24小时的CPU使用率峰值")
    path.unlink()

    events = _run(client, session_b, "帮我查一下过去24小时的CPU使用率峰值")
    ctx = _ctx_event(events)
    assert ctx["intent"] == "new_task"
    assert "本会话任务上下文" not in _last_system()
    results = _tool_results(events)
    assert results and results[-1]["is_error"] is True, "会话 B 不应复用会话 A 的结果"


def test_failed_tool_surfaces_next_turn(client, model_cfg):
    """场景 8：上一轮工具失败，下一轮必须识别为失败步骤而不是当作证据。"""
    session_id = client.post("/api/sessions", json={"title": "工具失败"}).json()["id"]
    first = _run(client, session_id, "读取文件缺失文件内容")
    results = _tool_results(first)
    assert results and results[-1]["is_error"] is True

    events = _run(client, session_id, "继续分析上面的结果")
    ctx = _ctx_event(events)
    assert ctx["intent"] == "continue"
    system = _last_system()
    assert "上一轮失败的步骤" in system
    assert "missing-ctx.txt" in system


def test_sdk_bridge_manifest_carries_reuse_flag():
    """场景 10：SDK 桥接清单必须携带复用开关（否则子进程无法去重）。"""
    from app.core.dsh_runtime import ModelParams, RuntimeContext
    from app.core.mcp_bridge import write_manifest

    ctx = RuntimeContext(model_params=ModelParams(), mode="agent", user_id="u1")
    ctx.reuse_tool_results = False
    path = write_manifest(ctx, "manifest-test-session")
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        assert data["session_id"] == "manifest-test-session"
        assert data["reuse_tool_results"] is False
    finally:
        Path(path).unlink(missing_ok=True)


def test_intent_classification_matrix():
    """场景 1/2/3/6/9：延续、修改、补充、纠正、新任务与歧义的判定矩阵。"""
    from app.core.session_context import classify_followup, wants_fresh_data

    assert classify_followup("继续", True)[0] == "continue"
    assert classify_followup("这份报告按内存维度再分析一下", True)[0] in ("modify", "supplement")
    assert classify_followup("补充一下磁盘使用率", True)[0] == "supplement"
    assert classify_followup("不对，峰值应该是 88%", True)[0] == "correct"
    assert classify_followup("新任务：写一个快速排序", True)[0] == "new_task"
    assert classify_followup("帮我查 CPU", False)[0] == "new_task"
    assert classify_followup("从节点开始的", True) == ("modify", True)
    assert classify_followup("从 node-1 开始", True) == ("modify", False)
    assert wants_fresh_data("重新查询最新数据") is True
    assert wants_fresh_data("这份报告改成表格") is False


def test_agent_tool_events_build_task_state():
    """多 Agent 入口：agent/tool 事件同样参与任务上下文还原。"""
    from app.database import SessionLocal
    from app.models import TraceEvent
    from app.core import session_context

    sid, rid = "team-ctx-session", "team-ctx-run"
    with SessionLocal() as db:
        db.query(TraceEvent).filter(TraceEvent.session_id == sid).delete()
        db.add(
            TraceEvent(
                session_id=sid,
                run_id=rid,
                seq=1,
                event_type="run/start",
                payload={"input_preview": "查询集群 CPU 峰值"},
            )
        )
        db.add(
            TraceEvent(
                session_id=sid,
                run_id=rid,
                seq=2,
                event_type="agent/tool",
                payload={
                    "member": "分析员",
                    "phase": "call",
                    "tool": "prometheus__query",
                    "arguments": {"query": "cpu", "range": "24h"},
                },
            )
        )
        db.add(
            TraceEvent(
                session_id=sid,
                run_id=rid,
                seq=3,
                event_type="agent/tool",
                payload={
                    "member": "分析员",
                    "phase": "result",
                    "tool": "prometheus__query",
                    "is_error": False,
                    "content": "CPU_PEAK=91%",
                },
            )
        )
        db.commit()
        state = session_context.build_task_state(db, sid)
        assert state is not None
        assert state.goal == "查询集群 CPU 峰值"
        assert [s.tool for s in state.steps] == ["prometheus__query"]
        assert state.steps[0].args == {"query": "cpu", "range": "24h"}
        assert state.conditions.get("时间范围")
        assert "cpu" in (state.conditions.get("指标") or "").lower()
        db.query(TraceEvent).filter(TraceEvent.session_id == sid).delete()
        db.commit()
