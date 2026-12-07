"""智能体工坊 · MCP 接入：生成时自动登记到平台 MCP 客户端并绑定。"""
from __future__ import annotations

import pytest


def test_generate_registers_mcp_and_binds_agent(client, monkeypatch):
    from app.core import agent_factory, mcp_registry

    async def fake_request(db, prompt):  # noqa: ANN001
        return {}

    async def fake_tools(server):  # noqa: ANN001
        return [{"name": "retrieve"}, {"name": "list_datasets"}]

    monkeypatch.setattr(agent_factory, "_request_config", fake_request)
    monkeypatch.setattr(mcp_registry, "list_server_tools", fake_tools)
    monkeypatch.setattr(mcp_registry, "write_patches", lambda servers: ())

    resp = client.post(
        "/api/agents/generate",
        json={
            "prompt": "创建一个 RAGFlow 知识库问答智能体，使用 MCP 检索资料",
            "mcp": {
                "name": "ragflow-test",
                "url": "http://10.1.2.3/mcp",
                "token": "Wk_test_token",
            },
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    warnings = " | ".join(data["warnings"])
    assert "已添加 MCP 服务" in warnings
    assert "MCP 连通正常" in warnings
    assert "2 个工具" in warnings

    servers = client.get("/api/mcp/servers").json()
    hit = next(item for item in servers if item["url"] == "http://10.1.2.3/mcp")
    try:
        assert hit["headers"]["Authorization"] == "Bearer Wk_test_token"
        assert hit["enabled"] is True
        assert hit["transport"] == "streamable-http"
        assert hit["id"] in data["config"]["mcp_server_ids"]
    finally:
        client.delete(f"/api/mcp/servers/{hit['id']}")


def test_generate_auto_registers_mcp_from_sentence(client, monkeypatch):
    from app.core import agent_factory, mcp_registry

    url = "http://10.6.6.6/mcp"
    token = "Wk_auto_123456"

    async def fake_request(db, prompt):  # noqa: ANN001
        return {
            "mcp_services": [
                {"name": "ragflow-auto", "url": url, "token": token}
            ]
        }

    async def fake_tools(server):  # noqa: ANN001
        return [{"name": "retrieve"}]

    monkeypatch.setattr(agent_factory, "_request_config", fake_request)
    monkeypatch.setattr(mcp_registry, "list_server_tools", fake_tools)
    monkeypatch.setattr(mcp_registry, "write_patches", lambda servers: ())

    resp = client.post(
        "/api/agents/generate",
        json={
            "prompt": f"把 {url} 接进来，token为{token}，做一个知识库问答助手"
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    warnings = " | ".join(data["warnings"])
    assert "已从一句话需求中识别并接入 MCP" in warnings
    assert "已添加 MCP 服务" in warnings

    servers = client.get("/api/mcp/servers").json()
    hit = next(item for item in servers if item["url"] == url)
    try:
        assert hit["headers"]["Authorization"] == f"Bearer {token}"
        assert hit["id"] in data["config"]["mcp_server_ids"]
    finally:
        client.delete(f"/api/mcp/servers/{hit['id']}")


def test_generate_regex_fallback_extracts_mcp(client, monkeypatch):
    from app.core import agent_factory, mcp_registry

    async def fake_request(db, prompt):  # noqa: ANN001
        return {}

    async def fake_tools(server):  # noqa: ANN001
        return []

    async def fake_diagnostic(server):  # noqa: ANN001
        return "HTTP 401 invalid authorization"

    monkeypatch.setattr(agent_factory, "_request_config", fake_request)
    monkeypatch.setattr(mcp_registry, "list_server_tools", fake_tools)
    monkeypatch.setattr(mcp_registry, "write_patches", lambda servers: ())
    monkeypatch.setattr(agent_factory, "_mcp_http_diagnostic", fake_diagnostic)

    url = "http://10.5.5.5/mcp"
    resp = client.post(
        "/api/agents/generate",
        json={
            "prompt": f"创建一个知识库助手，mcp为 {url} ，token为 Wk_regex_987654"
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "已从一句话需求中识别并接入 MCP" in " | ".join(data["warnings"])

    servers = client.get("/api/mcp/servers").json()
    hit = next(item for item in servers if item["url"] == url)
    try:
        assert hit["headers"]["Authorization"] == "Bearer Wk_regex_987654"
        assert hit["id"] in data["config"]["mcp_server_ids"]
    finally:
        client.delete(f"/api/mcp/servers/{hit['id']}")


def test_generate_reuses_existing_mcp_by_url(client, monkeypatch):
    from app.core import agent_factory, mcp_registry

    async def fake_request(db, prompt):  # noqa: ANN001
        return {}

    async def failing_tools(server):  # noqa: ANN001
        raise RuntimeError("invalid authorization")

    monkeypatch.setattr(agent_factory, "_request_config", fake_request)
    monkeypatch.setattr(mcp_registry, "list_server_tools", failing_tools)
    monkeypatch.setattr(mcp_registry, "write_patches", lambda servers: ())

    async def fake_diagnostic(server):  # noqa: ANN001
        return "HTTP 401 invalid authorization"

    monkeypatch.setattr(agent_factory, "_mcp_http_diagnostic", fake_diagnostic)

    payload = {
        "prompt": "RAGFlow 知识库助手",
        "mcp": {"url": "http://10.9.9.9/mcp", "token": "Wk_first"},
    }
    first = client.post("/api/agents/generate", json=payload)
    assert first.status_code == 200, first.text
    server = next(
        item
        for item in client.get("/api/mcp/servers").json()
        if item["url"] == "http://10.9.9.9/mcp"
    )
    try:
        second = client.post(
            "/api/agents/generate",
            json={
                "prompt": "RAGFlow 知识库助手",
                "mcp": {"url": "http://10.9.9.9/mcp", "token": "Wk_second"},
            },
        )
        assert second.status_code == 200, second.text
        assert "已复用平台已有的 MCP 服务" in " | ".join(second.json()["warnings"])
        assert "连通性检测失败" in " | ".join(second.json()["warnings"])
        assert "401" in " | ".join(second.json()["warnings"])
        rows = client.get("/api/mcp/servers").json()
        assert len([item for item in rows if item["url"] == "http://10.9.9.9/mcp"]) == 1
        updated = next(item for item in rows if item["url"] == "http://10.9.9.9/mcp")
        assert updated["headers"]["Authorization"] == "Bearer Wk_second"
    finally:
        client.delete(f"/api/mcp/servers/{server['id']}")
