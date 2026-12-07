"""记忆功能测试：配置开关、条目 CRUD、自动提取、相关度注入（端到端走 HTTP）。"""
from __future__ import annotations

import importlib
import json

import pytest


@pytest.fixture(autouse=True)
def _reset_memory(client):
    """每个用例前清空记忆并恢复默认（关闭），避免用例间互相污染。"""
    client.delete("/api/memory/items")
    client.put(
        "/api/memory/config",
        json={"enabled": False, "auto_capture": True, "inject_limit": 12},
    )
    yield
    client.delete("/api/memory/items")
    client.put(
        "/api/memory/config",
        json={"enabled": False, "auto_capture": True, "inject_limit": 12},
    )


def test_default_disabled(client):
    cfg = client.get("/api/memory/config").json()
    assert cfg["enabled"] is False
    assert cfg["auto_capture"] is True
    assert 1 <= cfg["inject_limit"] <= 50


def test_toggle_config_and_bounds(client):
    resp = client.put("/api/memory/config", json={"enabled": True, "inject_limit": 5})
    assert resp.status_code == 200
    assert resp.json()["enabled"] is True
    assert resp.json()["inject_limit"] == 5

    # 越界值应被 422 拦截，不会被写坏
    assert client.put("/api/memory/config", json={"inject_limit": 0}).status_code == 422
    assert client.put("/api/memory/config", json={"inject_limit": 999}).status_code == 422


def test_item_crud_and_dedupe(client):
    created = client.post(
        "/api/memory/items",
        json={"content": "我负责支付系统的稳定性", "category": "fact"},
    )
    assert created.status_code == 201
    item = created.json()
    assert item["source"] == "manual"
    assert item["category"] == "fact"

    # 相同内容（空白差异）不应重复入库
    dup = client.post(
        "/api/memory/items",
        json={"content": " 我负责支付系统的稳定性 ", "category": "fact"},
    )
    assert dup.status_code == 400

    listed = client.get("/api/memory/items").json()
    assert len(listed) == 1

    assert client.delete(f"/api/memory/items/{item['id']}").status_code == 200
    assert client.get("/api/memory/items").json() == []
    # 重复删除返回 404
    assert client.delete(f"/api/memory/items/{item['id']}").status_code == 404


def test_clear_items(client):
    for text in ("偏好用 Python", "默认使用 kubectl", "我在电商团队"):
        assert client.post("/api/memory/items", json={"content": text}).status_code == 201
    assert len(client.get("/api/memory/items").json()) == 3
    assert client.delete("/api/memory/items").json()["deleted"] == 3
    assert client.get("/api/memory/items").json() == []


def test_auth_required(base_url):
    import httpx

    with httpx.Client(base_url=base_url, timeout=10) as anon:
        assert anon.get("/api/memory/config").status_code == 401
        assert anon.get("/api/memory/items").status_code == 401


# ------------------------- 纯逻辑：提取与注入 ------------------------- #
def _svc(monkeypatch):
    """按测试环境重新导入服务层（conftest 在 import 前设置了 AIOPS_DATA_DIR）。"""
    import app.core.memory_service as mod

    return importlib.reload(mod)


def test_extract_candidates_rules(monkeypatch):
    svc = _svc(monkeypatch)

    got = svc.extract_candidates("请记住我负责支付系统。默认使用 Python 3.13")
    contents = [c["content"] for c in got]
    assert "我负责支付系统" in contents
    assert any("Python" in c for c in contents)

    # 提问句不记录，避免噪声
    assert svc.extract_candidates("什么是容器？") == []
    # 指令型
    cats = svc.extract_candidates("不要在生产环境执行删除操作")
    assert cats and cats[0]["category"] == "instruction"
    # 空串安全
    assert svc.extract_candidates("") == []


def test_capture_requires_enabled(client, monkeypatch):
    svc = _svc(monkeypatch)
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        # 默认关闭：不采集
        assert svc.capture_from_message(db, "admin", "记住我偏好深色主题") == []
        svc.update_setting(db, enabled=True)
        saved = svc.capture_from_message(db, "admin", "记住我偏好深色主题")
        assert len(saved) == 1
        assert saved[0].category == "preference" or "深色主题" in saved[0].content

        # 关闭自动提取后，即使开启记忆也不采集
        svc.update_setting(db, auto_capture=False)
        assert svc.capture_from_message(db, "admin", "记住我的工单系统叫 Zeus") == []
    finally:
        db.close()


def test_relevance_and_prompt_block(client, monkeypatch):
    svc = _svc(monkeypatch)
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        svc.update_setting(db, enabled=True, inject_limit=3)
        svc.add_item(db, "admin", "我负责支付系统的稳定性", category="fact")
        svc.add_item(db, "admin", "偏好使用 Python 写脚本", category="preference")
        svc.add_item(db, "admin", "值班时优先看 Prometheus 告警", category="instruction")

        # 与「支付系统」相关的查询应命中对应记忆
        picked = svc.select_relevant(db, "admin", "支付系统最近总是超时怎么办", limit=3)
        assert picked and "支付系统" in picked[0].content

        block, count, items = svc.build_prompt_block(db, "admin", "支付系统超时", limit=3)
        assert count >= 1
        assert len(items) == count
        assert "长期记忆" in block
        assert "支付系统" in block

        # 记忆关闭时不注入
        svc.update_setting(db, enabled=False)
        block2, count2, items2 = svc.build_prompt_block(db, "admin", "支付系统超时", limit=3)
        assert block2 == "" and count2 == 0 and items2 == []
    finally:
        db.close()


def test_memory_isolated_per_user(client, monkeypatch):
    svc = _svc(monkeypatch)
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        svc.update_setting(db, enabled=True)
        svc.add_item(db, "alice", "我负责网络设备巡检")
        assert svc.list_items(db, "bob") == []
        assert len(svc.list_items(db, "alice")) == 1
    finally:
        db.close()


def test_run_start_exposes_injected_memory_items(client):
    """run/start 下发本轮实际注入的记忆条目，前端才能白盒展示记忆抽屉。"""
    client.put(
        "/api/memory/config",
        json={"enabled": True, "auto_capture": True, "inject_limit": 5},
    )
    created = client.post(
        "/api/memory/items",
        json={"content": "我负责支付系统", "category": "fact"},
    ).json()
    session_id = client.post("/api/sessions", json={"title": "记忆白盒"}).json()["id"]
    run = client.post(
        f"/api/chat/sessions/{session_id}/runs", data={"text": "支付系统最近很慢"}
    )
    assert run.status_code == 201, run.text
    run_id = run.json()["run_id"]

    events: list[dict] = []
    with client.stream(
        "GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream"
    ) as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            events.append(event)
            if event["event_type"] in ("run/end", "error"):
                break

    start = next(e for e in events if e["event_type"] == "run/start")
    payload = start["payload"]
    assert payload["memory_injected"] >= 1
    assert any(
        item["id"] == created["id"] and "支付系统" in item["content"]
        for item in payload["memory_items"]
    )
