"""智能体一键生成 + 外部发布：接口与安全边界（端到端走 HTTP）。

覆盖点：
- 能力目录、规则兜底生成、确认创建（Preset + 发布凭证）；
- API Key / Widget Token 双凭证、错误凭证 401、停用 403；
- 非流式回答、SSE 增量协议、调用统计累计；
- 域名白名单校验、凭证轮换后旧凭证失效、吊销发布。
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest

PROMPT = "创建一个 AIOps 运维助手，能够查询 Prometheus 指标并分析日志进行故障定位。"


def _create_agent(client: httpx.Client, name: str = "测试运维助手") -> dict:
    config = {
        "name": name,
        "description": "用于接口测试的智能体",
        "system_prompt": "你是一名运维助手，请依据数据回答。",
        "mode": "aiops",
        "mcp_server_ids": [],
        "plugin_ids": [],
        "skill_ids": [],
        "kb_dataset_id": None,
        "suggest_enabled": False,
        "citation_enabled": False,
    }
    resp = client.post("/api/agents", json={"config": config})
    assert resp.status_code == 201, resp.text
    return resp.json()["deployment"]


def _delete_agent(client: httpx.Client, agent_id: str) -> None:
    client.delete(f"/api/agents/{agent_id}")


# --------------------------------------------------------------------------- #
# 生成与创建
# --------------------------------------------------------------------------- #
def test_catalog_contains_capabilities(client):
    resp = client.get("/api/agents/catalog")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    for key in ("mcp", "plugins", "skills", "datasets", "appearance"):
        assert key in data
        if key != "appearance":
            assert isinstance(data[key], list)


def test_generate_uses_rule_fallback(client, monkeypatch):
    from app.core import agent_factory

    async def fake_request(db, prompt):  # noqa: ANN001
        return {}

    monkeypatch.setattr(agent_factory, "_request_config", fake_request)
    resp = client.post("/api/agents/generate", json={"prompt": PROMPT})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    config = data["config"]
    assert config["generated_by"] == "rules"
    assert config["mode"] == "aiops"
    assert config["name"]
    assert config["system_prompt"]
    assert data["warnings"]


def test_generate_binds_preselected_capabilities(client, monkeypatch):
    """能力智能预判：插件 / 技能 / 知识库随请求强制绑定并写入提示。"""
    from app.core import agent_factory

    async def fake_request(db, prompt):  # noqa: ANN001
        return {}

    monkeypatch.setattr(agent_factory, "_request_config", fake_request)

    plugin = client.post(
        "/api/plugins",
        json={
            "key": "preselect-plugin",
            "name": "物流查询插件",
            "version": "1.0.0",
            "author": "tester",
            "description": "预选用例",
            "kind": "prompt",
            "system_prompt": "查询物流信息",
            "tools": [],
            "source": "local",
            "enabled": True,
        },
    ).json()
    skill = client.post(
        "/api/skills",
        json={
            "name": "趋势分析技能",
            "description": "预选用例",
            "instruction": "对数据做趋势分析",
            "enabled": True,
        },
    ).json()
    kb = client.post(
        "/api/kb", json={"name": "客服知识库", "description": "预选用例", "enabled": True}
    ).json()
    try:
        resp = client.post(
            "/api/agents/generate",
            json={
                "prompt": PROMPT,
                "plugin_ids": [plugin["id"]],
                "skill_ids": [skill["id"]],
                "kb_dataset_id": f"own:{kb['id']}",
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        config = data["config"]
        assert config["plugin_ids"][0] == plugin["id"]
        assert skill["id"] in config["skill_ids"]
        assert config["kb_dataset_id"] == f"own:{kb['id']}"
        assert config["kb_dataset_name"] == "客服知识库"
        joined = " ".join(data["warnings"])
        assert "已按能力预判绑定插件" in joined
        assert "已按能力预判绑定技能" in joined
        assert "已按能力预判绑定知识库：客服知识库" in joined

        # 失效的预选知识库只提示忽略，不阻断生成
        missing = client.post(
            "/api/agents/generate",
            json={"prompt": PROMPT, "kb_dataset_id": "own:missing"},
        )
        assert missing.status_code == 200, missing.text
        assert any("预选知识库不存在" in item for item in missing.json()["warnings"])
    finally:
        client.delete(f"/api/plugins/{plugin['id']}")
        client.delete(f"/api/skills/{skill['id']}")
        client.delete(f"/api/kb/{kb['id']}")


def test_create_agent_and_credentials(client):
    agent = _create_agent(client, "创建测试助手")
    try:
        assert agent["agent_id"].startswith("agent_")
        assert agent["api_key"].startswith("wxk_")
        assert agent["widget_token"].startswith("wwd_")
        assert agent["enabled"] is True
        assert agent["preset_id"]
        assert agent["created_by"] == "admin"
        detail = client.get(f"/api/agents/{agent['agent_id']}")
        assert detail.status_code == 200
        assert detail.json()["created_by"] == "admin"
        # 工坊生成的预设需标记来源，便于与平台默认预设在列表/下拉框中区分
        presets = client.get("/api/presets").json()
        preset = next(item for item in presets if item["id"] == agent["preset_id"])
        assert preset["origin"] == "studio"
    finally:
        _delete_agent(client, agent["agent_id"])


def test_agent_access_mode_defaults_to_workspace_and_is_updatable(client):
    agent = _create_agent(client, "权限测试助手")
    try:
        assert agent["access_mode"] == "workspace"
        updated = client.put(
            f"/api/agents/{agent['agent_id']}", json={"access_mode": "readonly"}
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["access_mode"] == "readonly"
        bad = client.put(
            f"/api/agents/{agent['agent_id']}", json={"access_mode": "root"}
        )
        assert bad.status_code == 400
    finally:
        _delete_agent(client, agent["agent_id"])


def test_generate_requires_prompt(client):
    assert client.post("/api/agents/generate", json={"prompt": "x"}).status_code == 422


# --------------------------------------------------------------------------- #
# 公开接口与安全
# --------------------------------------------------------------------------- #
def test_public_config_and_token_check(client):
    agent = _create_agent(client, "公开配置助手")
    try:
        ok = client.get(
            f"/api/public/agents/{agent['agent_id']}/config",
            params={"token": agent["widget_token"]},
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["appearance"]["icon"]

        bad = client.get(
            f"/api/public/agents/{agent['agent_id']}/config",
            params={"token": "wwd_wrong"},
        )
        assert bad.status_code == 401

        none = client.get(f"/api/public/agents/{agent['agent_id']}/config")
        assert none.status_code == 401
    finally:
        _delete_agent(client, agent["agent_id"])


def test_public_chat_non_stream_and_stats(client, monkeypatch):
    from app.core.run_manager import run_manager

    async def fake_run(*args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(final_response="pong", finish_reason="stop")

    monkeypatch.setattr(run_manager, "run_to_completion", fake_run)
    agent = _create_agent(client, "对话测试助手")
    try:
        resp = client.post(
            f"/api/public/agents/{agent['agent_id']}/chat",
            params={"token": agent["api_key"]},
            json={"message": "你好", "stream": False},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["content"] == "pong"
        assert data["session_id"]

        # 第二轮复用会话
        again = client.post(
            f"/api/public/agents/{agent['agent_id']}/chat",
            params={"token": agent["api_key"]},
            json={"message": "再说一次", "session_id": data["session_id"]},
        )
        assert again.status_code == 200
        assert again.json()["session_id"] == data["session_id"]

        stats = client.get(f"/api/agents/{agent['agent_id']}/stats")
        assert stats.status_code == 200
        assert stats.json()["call_count"] >= 2
        assert stats.json()["message_count"] >= 2
    finally:
        _delete_agent(client, agent["agent_id"])


def test_public_workspace_download_with_agent_token(client, monkeypatch):
    from pathlib import Path

    from app.core import workspace_tools
    from app.core.run_manager import run_manager

    async def fake_run(*args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(final_response="ok", finish_reason="stop")

    monkeypatch.setattr(run_manager, "run_to_completion", fake_run)
    agent = _create_agent(client, "下载测试助手")
    name = f"reports/public-download-{agent['agent_id']}.txt"
    session_id = ""
    try:
        resp = client.post(
            f"/api/public/agents/{agent['agent_id']}/chat",
            params={"token": agent["api_key"]},
            json={"message": "你好"},
        )
        assert resp.status_code == 200, resp.text
        session_id = resp.json()["session_id"]
        workspace_tools.write_file(session_id, name, "hello-doc")

        ok = client.get(
            f"/api/public/agents/{agent['agent_id']}/workspace/{session_id}/download",
            params={"token": agent["api_key"], "path": name},
        )
        assert ok.status_code == 200, ok.text
        assert ok.text == "hello-doc"

        denied = client.get(
            f"/api/public/agents/{agent['agent_id']}/workspace/{session_id}/download",
            params={"token": "invalid", "path": name},
        )
        assert denied.status_code in (401, 403)
    finally:
        if session_id:
            _root, target = workspace_tools.resolve_member(session_id, name)
            Path(target).unlink(missing_ok=True)
        _delete_agent(client, agent["agent_id"])


def test_public_chat_stream_protocol(client, monkeypatch):
    from app.core.run_manager import run_manager

    async def fake_start(*args, **kwargs):  # noqa: ANN002, ANN003
        return "run-test"

    def fake_subscribe(run_id):  # noqa: ANN001
        backlog = [
            {
                "event_type": "message/delta",
                "payload": {"text": "你好，"},
            },
            {
                "event_type": "message/delta",
                "payload": {"text": "这是流式回答"},
            },
            {
                "event_type": "run/end",
                "payload": {
                    "final_response": "你好，这是流式回答",
                    "finish_reason": "stop",
                    "duration_ms": 12,
                },
            },
        ]
        return asyncio.Queue(), backlog, True

    monkeypatch.setattr(run_manager, "start_run", fake_start)
    monkeypatch.setattr(run_manager, "subscribe", fake_subscribe)
    monkeypatch.setattr(run_manager, "unsubscribe", lambda *a, **k: None)

    agent = _create_agent(client, "流式测试助手")
    try:
        with client.stream(
            "POST",
            f"/api/public/agents/{agent['agent_id']}/chat",
            params={"token": agent["widget_token"]},
            json={"message": "你好", "stream": True},
        ) as resp:
            assert resp.status_code == 200
            body = "".join(resp.iter_text())
        assert "event: start" in body
        assert "event: delta" in body
        assert "这是流式回答" in body
        assert "event: done" in body
    finally:
        _delete_agent(client, agent["agent_id"])


def test_origin_whitelist(client):
    agent = _create_agent(client, "白名单助手")
    try:
        denied_before = client.get(
            f"/api/public/agents/{agent['agent_id']}/config",
            params={"token": agent["widget_token"], "origin": "https://evil.example.com"},
        )
        assert denied_before.status_code == 200  # 未配置白名单时不限制

        saved = client.put(
            f"/api/agents/{agent['agent_id']}",
            json={"allowed_origins": ["https://ops.example.com"]},
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["allowed_origins"] == ["https://ops.example.com"]

        denied = client.get(
            f"/api/public/agents/{agent['agent_id']}/config",
            params={"token": agent["widget_token"], "origin": "https://evil.example.com"},
        )
        assert denied.status_code == 403

        allowed = client.get(
            f"/api/public/agents/{agent['agent_id']}/config",
            params={"token": agent["widget_token"], "origin": "https://ops.example.com"},
        )
        assert allowed.status_code == 200
    finally:
        _delete_agent(client, agent["agent_id"])


def test_rotate_key_invalidates_old(client):
    agent = _create_agent(client, "轮换助手")
    try:
        old_key = agent["api_key"]
        rotated = client.post(
            f"/api/agents/{agent['agent_id']}/rotate-key", params={"kind": "api"}
        )
        assert rotated.status_code == 200, rotated.text
        new_key = rotated.json()["value"]
        assert new_key != old_key

        old = client.get(
            f"/api/public/agents/{agent['agent_id']}/config", params={"token": old_key}
        )
        assert old.status_code == 401
        fresh = client.get(
            f"/api/public/agents/{agent['agent_id']}/config", params={"token": new_key}
        )
        assert fresh.status_code == 200
    finally:
        _delete_agent(client, agent["agent_id"])


def test_clone_agent_copies_config(client):
    agent = _create_agent(client, "克隆源助手")
    clone = None
    try:
        resp = client.post(f"/api/agents/{agent['agent_id']}/clone")
        assert resp.status_code == 201, resp.text
        clone = resp.json()
        assert clone["name"] == "克隆源助手-副本"
        assert clone["agent_id"] != agent["agent_id"]
        assert clone["api_key"].startswith("wxk_")
        assert clone["widget_token"].startswith("wwd_")
        assert clone["preset_id"] != agent["preset_id"]
        presets = client.get("/api/presets").json()
        assert any(item["id"] == clone["preset_id"] for item in presets)
    finally:
        _delete_agent(client, agent["agent_id"])
        if clone:
            _delete_agent(client, clone["agent_id"])


def test_rate_limit_per_ip(client, monkeypatch):
    from app.core.run_manager import run_manager

    async def fake_run(*args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(final_response="pong", finish_reason="stop")

    monkeypatch.setattr(run_manager, "run_to_completion", fake_run)
    agent = _create_agent(client, "限流助手")
    try:
        saved = client.put(
            f"/api/agents/{agent['agent_id']}", json={"rate_limit_per_minute": 2}
        )
        assert saved.status_code == 200
        assert saved.json()["rate_limit_per_minute"] == 2

        for _ in range(2):
            ok = client.post(
                f"/api/public/agents/{agent['agent_id']}/chat",
                params={"token": agent["api_key"]},
                json={"message": "你好"},
            )
            assert ok.status_code == 200, ok.text
        blocked = client.post(
            f"/api/public/agents/{agent['agent_id']}/chat",
            params={"token": agent["api_key"]},
            json={"message": "你好"},
        )
        assert blocked.status_code == 429
        assert blocked.headers.get("Retry-After") == "60"
    finally:
        _delete_agent(client, agent["agent_id"])


def test_calls_drilldown_tokens_and_personalization(client, monkeypatch):
    from app.core.run_manager import run_manager
    from app.database import SessionLocal
    from app.models import Message

    async def fake_run(*args, **kwargs):  # noqa: ANN002, ANN003
        from app.database import SessionLocal
        from app.models import Message

        session_id = kwargs.get("session_id") or args[1]
        with SessionLocal() as db:
            db.add(
                Message(
                    session_id=session_id,
                    role="assistant",
                    content_blocks=[{"type": "text", "text": "pong"}],
                    total_tokens=42,
                )
            )
            db.commit()
        return SimpleNamespace(final_response="pong", finish_reason="stop")

    monkeypatch.setattr(run_manager, "run_to_completion", fake_run)
    agent = _create_agent(client, "明细测试助手")
    try:
        resp = client.post(
            f"/api/public/agents/{agent['agent_id']}/chat",
            params={"token": agent["api_key"]},
            json={"message": "请检查告警", "user_name": "张三", "user_id": "u-1"},
        )
        assert resp.status_code == 200, resp.text
        session_id = resp.json()["session_id"]

        from datetime import UTC, datetime

        today = datetime.now(UTC).date().isoformat()
        calls = client.get(
            f"/api/agents/{agent['agent_id']}/calls", params={"date": today}
        ).json()
        assert calls and calls[0]["question"] == "请检查告警"
        assert calls[0]["tokens"] == 42
        assert calls[0]["channel"] == "api"

        stats = client.get(f"/api/agents/{agent['agent_id']}/stats").json()
        assert stats["total_tokens"] >= 42
        assert stats["top_questions"][0] == "请检查告警"

        with SessionLocal() as db:
            message = (
                db.query(Message)
                .filter(Message.session_id == session_id, Message.role == "user")
                .first()
            )
            assert message is not None
            assert "张三" in message.content_blocks[0]["text"]
    finally:
        _delete_agent(client, agent["agent_id"])


def test_feedback_and_satisfaction(client, monkeypatch):
    from app.core.run_manager import run_manager

    async def fake_run(*args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(final_response="pong", finish_reason="stop")

    monkeypatch.setattr(run_manager, "run_to_completion", fake_run)
    agent = _create_agent(client, "反馈测试助手")
    try:
        chat = client.post(
            f"/api/public/agents/{agent['agent_id']}/chat",
            params={"token": agent["api_key"]},
            json={"message": "你好"},
        ).json()
        up = client.post(
            f"/api/public/agents/{agent['agent_id']}/feedback",
            params={"token": agent["api_key"]},
            json={
                "session_id": chat["session_id"],
                "message_id": "m-1",
                "rating": 1,
            },
        )
        assert up.status_code == 200, up.text
        stats = client.get(f"/api/agents/{agent['agent_id']}/stats").json()
        assert stats["feedback_up"] == 1
        assert stats["satisfaction_rate"] == 100.0

        down = client.post(
            f"/api/public/agents/{agent['agent_id']}/feedback",
            params={"token": agent["api_key"]},
            json={
                "session_id": chat["session_id"],
                "message_id": "m-1",
                "rating": -1,
            },
        )
        assert down.status_code == 200
        stats = client.get(f"/api/agents/{agent['agent_id']}/stats").json()
        assert stats["feedback_down"] == 1
        assert stats["satisfaction_rate"] == 0.0
    finally:
        _delete_agent(client, agent["agent_id"])


def test_version_rollback_and_canary(client, monkeypatch):
    from app.core.run_manager import run_manager
    from app.database import SessionLocal
    from app.models import AgentVersion, ChatSession

    async def fake_run(*args, **kwargs):  # noqa: ANN002, ANN003
        return SimpleNamespace(final_response="pong", finish_reason="stop")

    monkeypatch.setattr(run_manager, "run_to_completion", fake_run)
    agent = _create_agent(client, "版本测试助手")
    try:
        version = client.post(f"/api/agents/{agent['agent_id']}/versions")
        assert version.status_code == 201, version.text
        snapshot = version.json()
        assert snapshot["label"] == "v1"
        versions = client.get(f"/api/agents/{agent['agent_id']}/versions").json()
        assert len(versions) == 1

        changed = client.put(
            f"/api/agents/{agent['agent_id']}",
            json={"system_prompt": "修改后的提示词"},
        )
        assert changed.status_code == 200
        presets = client.get("/api/presets").json()
        preset = next(item for item in presets if item["id"] == agent["preset_id"])
        assert preset["system_prompt"] == "修改后的提示词"

        rolled = client.post(
            f"/api/agents/{agent['agent_id']}/versions/{snapshot['id']}/rollback"
        )
        assert rolled.status_code == 200, rolled.text
        presets = client.get("/api/presets").json()
        preset = next(item for item in presets if item["id"] == agent["preset_id"])
        assert preset["system_prompt"] == "你是一名运维助手，请依据数据回答。"

        canary = client.put(
            f"/api/agents/{agent['agent_id']}/canary",
            json={"version_id": snapshot["id"], "percent": 100},
        )
        assert canary.status_code == 200, canary.text
        assert canary.json()["canary_percent"] == 100

        chat = client.post(
            f"/api/public/agents/{agent['agent_id']}/chat",
            params={"token": agent["api_key"]},
            json={"message": "你好"},
        )
        assert chat.status_code == 200, chat.text
        with SessionLocal() as db:
            row = db.get(AgentVersion, snapshot["id"])
            assert row is not None and row.runtime_preset_id
            session = db.get(ChatSession, chat.json()["session_id"])
            assert session is not None
            assert session.preset_id == row.runtime_preset_id
        visible = [item["id"] for item in client.get("/api/presets").json()]
        assert row.runtime_preset_id not in visible
    finally:
        _delete_agent(client, agent["agent_id"])


def test_disabled_and_revoked_agent(client):
    agent = _create_agent(client, "停用助手")
    disabled = client.put(
        f"/api/agents/{agent['agent_id']}", json={"enabled": False}
    )
    assert disabled.status_code == 200
    blocked = client.get(
        f"/api/public/agents/{agent['agent_id']}/config",
        params={"token": agent["widget_token"]},
    )
    assert blocked.status_code == 403

    assert client.delete(f"/api/agents/{agent['agent_id']}").status_code == 204
    gone = client.get(
        f"/api/public/agents/{agent['agent_id']}/config",
        params={"token": agent["widget_token"]},
    )
    assert gone.status_code == 404
