"""Token 用量统计聚合测试：每日趋势、模型/会话分布、时区折算与最近调用。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.api.usage import build_usage_stats


def _ev(event_id: int, created_at: datetime, payload: dict, session_id: str = "sess-1"):
    return SimpleNamespace(
        id=event_id,
        event_type="turn/usage",
        payload=payload,
        created_at=created_at,
        session_id=session_id,
        run_id=f"run-{event_id}",
    )


def test_usage_stats_aggregates_by_day_model_and_session():
    # UTC+8：UTC 2026-01-01T01:00 = 本地 2026-01-01 09:00
    now = datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc)  # 本地 12:00
    events = [
        _ev(
            3,
            datetime(2026, 1, 1, 3, 0),
            {"model": "qwen3.8-27b", "prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        ),
        _ev(
            2,
            datetime(2026, 1, 1, 2, 0),
            {"model": "qwen3.8-27b", "prompt_tokens": 60, "completion_tokens": 10, "total_tokens": 70},
        ),
        _ev(
            1,
            datetime(2025, 12, 31, 15, 0),  # 本地 2025-12-31 23:00
            {"model": "other", "prompt_tokens": 30, "completion_tokens": 5},
            session_id="sess-2",
        ),
    ]

    stats = build_usage_stats(
        events,
        {"sess-1": "磁盘巡检"},
        days=3,
        tz_offset=-480,
        now=now,
    )

    assert stats["today"]["date"] == "2026-01-01"
    assert stats["today"]["total_tokens"] == 190
    assert stats["today"]["calls"] == 2
    assert stats["total"]["total_tokens"] == 225
    assert [d["date"] for d in stats["by_day"]] == ["2025-12-30", "2025-12-31", "2026-01-01"]
    assert stats["by_day"][-1]["total_tokens"] == 190
    assert stats["by_day"][-2]["total_tokens"] == 35
    assert stats["by_model"][0]["model"] == "qwen3.8-27b"
    assert stats["by_model"][0]["total_tokens"] == 190
    assert stats["by_session"][0]["title"] == "磁盘巡检"
    assert stats["recent"][0]["total_tokens"] == 120
    assert stats["recent"][0]["time"].startswith("2026-01-01T11:00")


def test_usage_stats_handles_empty_events():
    stats = build_usage_stats([], {}, days=7, tz_offset=-480, now=datetime(2026, 1, 1, 0, 0))
    assert stats["today"]["total_tokens"] == 0
    assert stats["total"]["calls"] == 0
    assert len(stats["by_day"]) == 7
    assert stats["by_model"] == []
    assert stats["recent"] == []
    assert stats["today"]["date"] == "2026-01-01"


def test_usage_stats_by_user_breakdown():
    now = datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc)
    events = [
        _ev(2, datetime(2026, 1, 1, 3, 0), {"model": "m", "total_tokens": 120}, session_id="s-a"),
        _ev(1, datetime(2026, 1, 1, 2, 0), {"model": "m", "total_tokens": 70}, session_id="s-b"),
    ]
    stats = build_usage_stats(
        events,
        {},
        days=2,
        tz_offset=-480,
        now=now,
        session_users={"s-a": "admin", "s-b": "bob"},
    )
    assert {u["user"] for u in stats["by_user"]} == {"admin", "bob"}
    assert stats["by_user"][0]["user"] == "admin"
    assert stats["by_user"][0]["total_tokens"] == 120


def test_usage_stats_splits_published_agents_from_user_rank():
    """对外智能体（published:agent_id）单独聚合，不混入用户排行。"""
    now = datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc)
    events = [
        _ev(3, datetime(2026, 1, 1, 3, 0), {"model": "m", "total_tokens": 120}, session_id="s-pub-1"),
        _ev(2, datetime(2026, 1, 1, 2, 30), {"model": "m", "total_tokens": 80}, session_id="s-pub-2"),
        _ev(1, datetime(2026, 1, 1, 2, 0), {"model": "m", "total_tokens": 70}, session_id="s-user"),
    ]
    stats = build_usage_stats(
        events,
        {},
        days=2,
        tz_offset=-480,
        now=now,
        session_users={
            "s-pub-1": "published:agent_abc",
            "s-pub-2": "published:agent_abc",
            "s-user": "admin",
        },
        agent_names={"agent_abc": "运维指标助手"},
    )

    assert [u["user"] for u in stats["by_user"]] == ["admin"]
    assert stats["by_user"][0]["total_tokens"] == 70
    assert len(stats["by_agent"]) == 1
    assert stats["by_agent"][0]["agent"] == "运维指标助手"
    assert stats["by_agent"][0]["agent_id"] == "agent_abc"
    assert stats["by_agent"][0]["total_tokens"] == 200
    assert all(not u["user"].startswith("published:") for u in stats["by_user"])


def test_usage_stats_by_user_empty_without_session_users():
    now = datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc)
    events = [_ev(1, datetime(2026, 1, 1, 3, 0), {"model": "m", "total_tokens": 120})]
    stats = build_usage_stats(events, {}, days=2, tz_offset=-480, now=now)
    assert stats["by_user"] == []


def test_run_end_and_message_carry_accumulated_usage(client, monkeypatch):
    """一轮内多次模型请求的 turn/usage 累计后写入助手消息，并随 run/end 下发。"""
    import json

    from app.core import run_manager as rm
    from app.core.dsh_runtime import RunResult

    class _FakeRuntime:
        def __init__(self, context):
            self.context = context

        async def run(self, session_id, blocks, on_event):
            on_event("message/delta", {"text": "好的"})
            on_event(
                "turn/usage",
                {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200},
            )
            on_event(
                "turn/usage",
                {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            )
            return RunResult(session_id=session_id, final_response="好的", finish_reason="completed")

        async def close(self) -> None:
            return None

    monkeypatch.setattr(rm, "DshRuntime", _FakeRuntime)

    resp = client.post("/api/sessions", json={"title": "token 统计"})
    assert resp.status_code == 201, resp.text
    session_id = resp.json()["id"]

    resp = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "你好"})
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["run_id"]

    events: list[dict] = []
    with client.stream("GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream") as stream:
        assert stream.status_code == 200
        for line in stream.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            events.append(event)
            if event["event_type"] in ("run/end", "error"):
                break

    end = events[-1]
    assert end["event_type"] == "run/end"
    assert end["payload"]["usage"] == {
        "prompt_tokens": 1100,
        "completion_tokens": 250,
        "total_tokens": 1350,
    }

    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    assistant = [m for m in messages if m["role"] == "assistant"][-1]
    assert assistant["prompt_tokens"] == 1100
    assert assistant["completion_tokens"] == 250
    assert assistant["total_tokens"] == 1350


def _run_once(http, session_id: str) -> None:
    run = http.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "你好"}).json()
    with http.stream(
        "GET", f"/api/chat/sessions/{session_id}/runs/{run['run_id']}/stream"
    ) as stream:
        for line in stream.iter_lines():
            if line.startswith("data: ") and '"run/end"' in line:
                break


def test_usage_isolated_by_user(client, monkeypatch):
    """用量统计用户隔离：普通用户只看自己的，管理员看全部并含用户排行。"""
    from app.core import run_manager as rm
    from app.core.dsh_runtime import RunResult
    from tests.test_sessions_isolation import _client_for

    class _FakeRuntime:
        def __init__(self, context):
            self.context = context

        async def run(self, session_id, blocks, on_event):
            on_event("message/delta", {"text": "好的"})
            on_event(
                "turn/usage",
                {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
            )
            return RunResult(session_id=session_id, final_response="好的", finish_reason="completed")

        async def close(self) -> None:
            return None

    monkeypatch.setattr(rm, "DshRuntime", _FakeRuntime)

    admin_sid = client.post("/api/sessions", json={"title": "admin 用量"}).json()["id"]
    _run_once(client, admin_sid)

    with _client_for("bob") as bob:
        bob_sid = bob.post("/api/sessions", json={"title": "bob 用量"}).json()["id"]
        _run_once(bob, bob_sid)

        bob_stats = bob.get("/api/usage/stats").json()
        assert bob_stats["is_admin"] is False
        assert bob_stats["total"]["total_tokens"] == 110
        assert all(s["session_id"] != admin_sid for s in bob_stats["by_session"])
        assert bob_stats["by_user"] == []

    admin_stats = client.get("/api/usage/stats").json()
    assert admin_stats["is_admin"] is True
    assert admin_stats["total"]["total_tokens"] >= 220
    users = {u["user"] for u in admin_stats["by_user"]}
    assert {"admin", "bob"} <= users
