"""回归测试：思考字段兼容 + Agent 模式历史继承（真实流式路径）。"""
from __future__ import annotations

import json
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

FAKE_PORT = 18099
FAKE_BASE = f"http://127.0.0.1:{FAKE_PORT}/v1"

captured_requests: list[dict] = []
# 由用例切换：thinking=返回 thinking 字段的推理；default=普通回答
RESPONSE_MODE = {"mode": "default"}

fake_app = FastAPI()


@fake_app.get("/v1/models")
def models() -> dict:
    return {"object": "list", "data": [{"id": "qwen3.8-27b", "object": "model"}]}


@fake_app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    captured_requests.append(body)
    mode = RESPONSE_MODE["mode"]

    def gen():
        if mode == "doc" and not any(m.get("role") == "tool" for m in body["messages"]):
            # 第一轮：模型调用 office 工具生成 Word
            args = json.dumps(
                {"path": "reports/回归文档.docx", "title": "回归", "content": "# 回归测试\n正文"},
                ensure_ascii=False,
            )
            chunk = {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_doc",
                                    "type": "function",
                                    "function": {"name": "office__create_word", "arguments": args},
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
        if mode == "doc":
            # 第二轮：故意不输出下载链接，验证机制层兜底
            yield f"data: {json.dumps({'choices': [{'delta': {'content': '文档已整理完成。'}}]}, ensure_ascii=False)}\n\n"
        elif mode == "thinking":
            # 模拟只返回 thinking 字段的网关（Ollama / llama.cpp 兼容层）
            for piece in ["先梳理需求，", "再给出答案。"]:
                yield f"data: {json.dumps({'choices': [{'delta': {'thinking': piece}}]}, ensure_ascii=False)}\n\n"
            for piece in ["答案：", "42。"]:
                yield f"data: {json.dumps({'choices': [{'delta': {'content': piece}}]}, ensure_ascii=False)}\n\n"
        else:
            for piece in ["已记住", "暗号。"]:
                yield f"data: {json.dumps({'choices': [{'delta': {'content': piece}}]}, ensure_ascii=False)}\n\n"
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
def qwen_config(client, fake_llm):
    cfg = client.post(
        "/api/models",
        json={
            "name": "qwen-fake-ctx",
            "provider": "custom",
            "model": "qwen3.8-27b",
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
    events = []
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


def test_thinking_field_is_streamed(client, qwen_config):
    """网关把推理放在 thinking 字段时，也必须展示思考过程。"""
    RESPONSE_MODE["mode"] = "thinking"
    session_id = client.post("/api/sessions", json={"title": "thinking 字段"}).json()["id"]
    run = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "1+1 等于几"}).json()

    events = _stream(client, session_id, run["run_id"])
    reasoning = "".join(
        e["payload"]["text"] for e in events if e["event_type"] == "message/reasoning/delta"
    )
    assert reasoning == "先梳理需求，再给出答案。"
    final = events[-1]["payload"]
    assert final["final_response"] == "答案：42。"
    assert final["reasoning"] == reasoning

    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    assistant = messages[-1]
    assert [b["type"] for b in assistant["content_blocks"]] == ["reasoning", "text"]
    RESPONSE_MODE["mode"] = "default"


def test_agent_mode_inherits_previous_turn(client, qwen_config):
    """Agent 模式连续追问：第二次请求必须携带上一轮问答（此前缺失的 bug）。"""
    RESPONSE_MODE["mode"] = "default"
    session_id = client.post("/api/sessions", json={"title": "历史继承"}).json()["id"]

    captured_requests.clear()
    r1 = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "记住暗号是42"}).json()
    _stream(client, session_id, r1["run_id"])
    assert captured_requests and captured_requests[-1]["messages"][-1]["content"] == "记住暗号是42"

    r2 = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "暗号是多少"}).json()
    _stream(client, session_id, r2["run_id"])

    messages = captured_requests[-1]["messages"]
    contents = [m["content"] for m in messages if isinstance(m.get("content"), str)]
    assert "记住暗号是42" in contents, "第二轮未继承上一轮用户消息"
    assert "已记住暗号。" in contents, "第二轮未继承上一轮助手回复"
    # 当前问题不被历史重复注入（只应出现一次，且位于最后）
    assert contents[-1] == "暗号是多少"
    assert sum(1 for c in contents if c == "暗号是多少") == 1


def test_generated_document_gets_preview_and_download_link(client, qwen_config):
    """模型不输出链接时，机制层也要补出可预览、可下载的文档卡片。"""
    RESPONSE_MODE["mode"] = "doc"
    session_id = client.post("/api/sessions", json={"title": "文档兜底"}).json()["id"]
    run = client.post(
        f"/api/chat/sessions/{session_id}/runs", data={"text": "整理成 Word 文档"}
    ).json()

    events = _stream(client, session_id, run["run_id"])
    final = events[-1]["payload"]
    text = final["final_response"]
    assert "文档已整理完成。" in text
    # 自动补的链接：前端渲染为「下载 + 预览」文档卡片
    assert "生成的文件（支持在线预览与下载）" in text
    assert f"/api/workspace/sessions/{session_id}/download?path=reports/" in text
    assert "回归文档.docx" in text

    # 落库内容与流式一致，刷新后依然可预览下载
    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    persisted = "".join(
        b.get("text", "") for b in messages[-1]["content_blocks"] if b.get("type") == "text"
    )
    assert "download?path=reports/" in persisted
    RESPONSE_MODE["mode"] = "default"
