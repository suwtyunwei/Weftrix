"""智能体运行模型选择：生成时绑定 + 运行时优先使用预设模型。"""
from __future__ import annotations

from app.core.runtime_context import build_runtime_context
from app.database import SessionLocal
from app.models import ChatSession, ModelConfig, Preset


def _make_model(db, name: str) -> ModelConfig:
    row = ModelConfig(
        name=name,
        provider="deepseek",
        model=name,
        base_url="https://api.deepseek.com",
        api_key="sk-test",
        is_active=False,
    )
    db.add(row)
    db.flush()
    return row


def test_generate_and_create_with_selected_model(client, monkeypatch):
    from app.core import agent_factory

    async def fake_request(db, prompt):  # noqa: ANN001
        return {}

    monkeypatch.setattr(agent_factory, "_request_config", fake_request)
    db = SessionLocal()
    try:
        model = _make_model(db, "studio-selected-model")
        db.commit()
        model_id = model.id
    finally:
        db.close()

    resp = client.post(
        "/api/agents/generate",
        json={
            "prompt": "创建一个知识库问答智能体",
            "model_config_id": model_id,
        },
    )
    assert resp.status_code == 200, resp.text
    config = resp.json()["config"]
    assert config["model_config_id"] == model_id

    created = client.post("/api/agents", json={"config": config})
    assert created.status_code == 201, created.text
    preset_id = created.json()["deployment"]["preset_id"]
    rows = client.get("/api/presets").json()
    hit = next(item for item in rows if item["id"] == preset_id)
    assert hit["model_config_id"] == model_id


def test_preset_model_overrides_session_model():
    db = SessionLocal()
    try:
        session_model = _make_model(db, "session-picked-model")
        preset_model = _make_model(db, "agent-bound-model")
        preset = Preset(
            name="模型优先级测试",
            system_prompt="你是测试助手",
            model_config_id=preset_model.id,
        )
        db.add(preset)
        db.flush()
        session = ChatSession(
            id="test-model-priority-session",
            title="模型优先级",
            preset_id=preset.id,
            model_config_id=session_model.id,
        )
        db.add(session)
        db.commit()

        ctx = build_runtime_context(db, session, text="你好")
        assert ctx.model_params.model == "agent-bound-model"
    finally:
        db.rollback()
        db.close()
