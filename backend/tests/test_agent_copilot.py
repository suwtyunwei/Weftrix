"""配置工作台 AI 能力：指令解析、冲突检测、沙箱推演的接口契约。

三类能力当前由 Mock 推演实现，这里锁定返回结构与修复闭环，
确保后续替换为大模型时前端协议不发生破坏性变化。
"""
from __future__ import annotations

import httpx

BASE_CONFIG = {
    "name": "运维助手",
    "description": "负责日常运维问答",
    "system_prompt": "你是一名运维助手，回答要给出依据。",
    "mode": "aiops",
    "mcp_server_ids": [],
    "plugin_ids": [],
    "skill_ids": [],
    "kb_dataset_id": None,
    "kb_dataset_name": "",
    "suggest_enabled": False,
    "citation_enabled": False,
    "workflow": ["接收问题", "给出答复"],
    "tool_plan": [],
}


def _create_kb(client: httpx.Client) -> dict:
    resp = client.post(
        "/api/kb",
        json={"name": "工作台测试知识库", "description": "冲突检测用例", "enabled": True},
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def test_instruction_refines_prompt(client):
    resp = client.post(
        "/api/agents/assistant/instruction",
        json={"instruction": "优化提示词让它更专业", "config": BASE_CONFIG},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["generated_by"] == "mock"
    assert data["reply"]
    assert "【表达规范】" in data["patch"]["system_prompt"]
    assert any("专业" in item for item in data["notes"])


def test_instruction_binds_knowledge_base(client):
    kb = _create_kb(client)
    try:
        resp = client.post(
            "/api/agents/assistant/instruction",
            json={"instruction": "请优先检索知识库并标注引用", "config": BASE_CONFIG},
        )
        assert resp.status_code == 200, resp.text
        patch = resp.json()["patch"]
        assert patch["kb_dataset_id"] == f"own:{kb['id']}"
        assert patch["kb_dataset_name"] == kb["name"]
        assert patch["citation_enabled"] is True
    finally:
        client.delete(f"/api/kb/{kb['id']}")


def test_conflicts_detect_knowledge_gap_and_fix_closes_loop(client):
    kb = _create_kb(client)
    try:
        config = {
            **BASE_CONFIG,
            "system_prompt": "回答前必须检索知识库，并标注引用来源。",
        }
        resp = client.post("/api/agents/assistant/conflicts", json={"config": config})
        assert resp.status_code == 200, resp.text
        conflicts = resp.json()["conflicts"]
        target = next(item for item in conflicts if item["id"] == "kb-required")
        assert target["severity"] == "error"
        assert target["target"] == "kb"
        assert target["target_label"] == "知识库"
        assert target["fix"]["kb_dataset_id"] == f"own:{kb['id']}"

        # 应用一键修复补丁后，冲突应被消除
        fixed = {**config, **target["fix"]}
        again = client.post("/api/agents/assistant/conflicts", json={"config": fixed})
        assert again.status_code == 200, again.text
        ids = [item["id"] for item in again.json()["conflicts"]]
        assert "kb-required" not in ids
    finally:
        client.delete(f"/api/kb/{kb['id']}")


def test_conflicts_report_workflow_gap(client):
    config = {**BASE_CONFIG, "workflow": []}
    resp = client.post("/api/agents/assistant/conflicts", json={"config": config})
    assert resp.status_code == 200, resp.text
    conflict = next(
        item for item in resp.json()["conflicts"] if item["id"] == "workflow-empty"
    )
    assert conflict["fix"]["workflow"]
    assert conflict["target_label"] == "工作流程"


def test_conflicts_clean_config_returns_empty(client):
    config = {
        **BASE_CONFIG,
        "system_prompt": "你是一名运维助手，只基于模型自身知识作答，并给出推理依据。",
    }
    resp = client.post("/api/agents/assistant/conflicts", json={"config": config})
    assert resp.status_code == 200, resp.text
    assert resp.json()["conflicts"] == []


def test_sandbox_returns_config_aware_reply(client):
    kb = _create_kb(client)
    try:
        config = {
            **BASE_CONFIG,
            "kb_dataset_id": f"own:{kb['id']}",
            "kb_dataset_name": kb["name"],
            "citation_enabled": True,
        }
        resp = client.post(
            "/api/agents/assistant/sandbox",
            json={"config": config, "question": "你能做什么？"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["model"] == "copilot-mock"
        assert data["latency_ms"] > 0
        assert data["tokens"] > 0
        assert "运维助手" in data["reply"]
        assert kb["name"] in data["reply"]
        assert "你能做什么" in data["reply"]
    finally:
        client.delete(f"/api/kb/{kb['id']}")


def test_instruction_requires_non_empty_text(client):
    resp = client.post(
        "/api/agents/assistant/instruction",
        json={"instruction": "", "config": BASE_CONFIG},
    )
    assert resp.status_code == 422
