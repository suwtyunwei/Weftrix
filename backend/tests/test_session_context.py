"""全局会话上下文复用测试：历史继承 / 任务产物 / 工具结果复用 / 会话隔离。"""
from __future__ import annotations

import uuid

from app.core import session_context
from app.database import SessionLocal
from app.models import Message, TraceEvent


def _session(client, title: str = "上下文复用") -> str:
    resp = client.post("/api/sessions", json={"title": title})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _add_message(session_id: str, role: str, text: str) -> None:
    with SessionLocal() as db:
        db.add(
            Message(
                session_id=session_id,
                role=role,
                content_blocks=[{"type": "text", "text": text}],
            )
        )
        db.commit()


def _add_trace(session_id: str, run_id: str, tool: str, args: dict, result: str, **kwargs) -> None:
    with SessionLocal() as db:
        db.add(
            TraceEvent(
                session_id=session_id,
                run_id=run_id,
                seq=1,
                event_type="tool/call",
                payload={"tool": tool, "arguments": args},
            )
        )
        db.add(
            TraceEvent(
                session_id=session_id,
                run_id=run_id,
                seq=2,
                event_type="tool/result",
                payload={"tool": tool, "content": result, **kwargs},
            )
        )
        db.commit()


# ---------------------------------------------------------------- 关键词判定
def test_wants_fresh_data():
    assert session_context.wants_fresh_data("重新查询一次最新的磁盘使用率")
    assert session_context.wants_fresh_data("请再执行一次")
    assert session_context.wants_fresh_data("给我最新的数据")
    assert session_context.wants_fresh_data("refresh the report")
    assert not session_context.wants_fresh_data("把上面的结果生成一份 Word")


def test_reusable_tool_guard():
    assert session_context.reusable_tool("mcp__prometheus__range_query")
    assert session_context.reusable_tool("kb_search")
    assert not session_context.reusable_tool("fs__write_file")
    assert not session_context.reusable_tool("shell__exec")
    assert not session_context.reusable_tool("office__create_word")
    assert not session_context.reusable_tool("plugin__demo__submit")
    assert not session_context.reusable_tool("")


# ---------------------------------------------------------------- 历史继承
def test_history_messages_inherit_and_isolate(client):
    s1 = _session(client, "会话一")
    s2 = _session(client, "会话二")
    _add_message(s1, "user", "第一问")
    _add_message(s1, "assistant", "第一答")
    _add_message(s1, "user", "第二问")
    _add_message(s1, "assistant", "第二答")
    _add_message(s2, "user", "另一个会话的问题")

    with SessionLocal() as db:
        history = session_context.history_messages(db, s1)
    assert [item["content"] for item in history] == ["第一问", "第一答", "第二问", "第二答"]
    # 会话隔离：不串入其他会话内容
    assert all("另一个会话" not in item["content"] for item in history)

    # 最新一条用户消息由本次 blocks 携带，默认从历史中排除
    _add_message(s1, "user", "第三问")
    with SessionLocal() as db:
        history = session_context.history_messages(db, s1)
    assert history[-1]["content"] == "第二答"


def test_history_skips_card_and_error_blocks(client):
    session_id = _session(client, "卡片过滤")
    with SessionLocal() as db:
        db.add(
            Message(
                session_id=session_id,
                role="assistant",
                content_blocks=[
                    {"type": "reasoning", "text": "内部推理"},
                    {"type": "mode_suggestion", "text": "建议切换模式"},
                    {"type": "text", "text": "真正的回答"},
                ],
            )
        )
        db.commit()
    with SessionLocal() as db:
        history = session_context.history_messages(db, session_id)
    assert [item["content"] for item in history] == ["真正的回答"]


# ---------------------------------------------------------------- 任务产物
def test_recent_artifacts_pair_and_filter(client):
    session_id = _session(client, "任务产物")
    run_id = f"run{uuid.uuid4().hex[:8]}"
    _add_trace(
        session_id,
        run_id,
        "mcp__prometheus__instant_query",
        {"query": "up"},
        "metric=up value=1",
    )
    # 写类工具不进产物
    _add_trace(session_id, run_id, "fs__write_file", {"path": "a.md"}, "ok")
    # 失败结果不进产物
    _add_trace(session_id, run_id, "mcp__db__query", {"sql": "select 1"}, "boom", is_error=True)

    with SessionLocal() as db:
        artifacts = session_context.recent_artifacts(db, session_id)
    assert len(artifacts) == 1
    assert artifacts[0].tool == "mcp__prometheus__instant_query"
    assert artifacts[0].args == {"query": "up"}
    assert "value=1" in artifacts[0].result

    with SessionLocal() as db:
        prompt = session_context.build_reuse_context(db, session_id, "把上面的结果生成 Word").prompt
    assert "可复用的历史任务结果" in prompt
    assert "instant_query" in prompt


def test_fresh_request_disables_artifacts(client):
    session_id = _session(client, "最新数据")
    _add_trace(
        session_id,
        f"run{uuid.uuid4().hex[:8]}",
        "mcp__prometheus__instant_query",
        {"query": "up"},
        "metric=up value=1",
    )
    with SessionLocal() as db:
        reuse = session_context.build_reuse_context(db, session_id, "重新查询最新的 up 指标")
    assert reuse.allow_reuse is False
    assert reuse.artifacts == []
    assert "可复用的历史任务结果" not in reuse.artifacts_text


# ---------------------------------------------------------------- 机制层缓存
def test_tool_result_cache_record_lookup_and_clear(client):
    session_id = _session(client, "缓存")
    session_context.record_tool_result(session_id, "mcp__demo__query", {"q": "x"}, "结果A")
    assert (
        session_context.lookup_tool_result(session_id, "mcp__demo__query", {"q": "x"})
        == "结果A"
    )
    # 参数不同不复用
    assert session_context.lookup_tool_result(session_id, "mcp__demo__query", {"q": "y"}) is None
    # 写类工具不缓存
    session_context.record_tool_result(session_id, "fs__write_file", {"path": "a"}, "ok")
    assert session_context.lookup_tool_result(session_id, "fs__write_file", {"path": "a"}) is None
    session_context.clear_session_cache(session_id)
    assert session_context.lookup_tool_result(session_id, "mcp__demo__query", {"q": "x"}) is None


def test_lookup_falls_back_to_trace_events(client):
    session_id = _session(client, "轨迹回填")
    _add_trace(
        session_id,
        f"run{uuid.uuid4().hex[:8]}",
        "mcp__prometheus__instant_query",
        {"query": "cpu"},
        "cpu=42%",
    )
    session_context.clear_session_cache(session_id)
    result = session_context.lookup_tool_result(
        session_id,
        "mcp__prometheus__instant_query",
        {"query": "cpu"},
        session_factory=SessionLocal,
    )
    assert result is not None and "cpu=42%" in result
