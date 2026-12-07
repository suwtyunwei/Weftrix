"""Memory Center 升级测试：四类记忆、去重合并、审核、Token 预算、异步提取与配置隔离。"""
from __future__ import annotations

import asyncio

import pytest

from app.database import SessionLocal
from app.models import MemoryExtractionJob


@pytest.fixture(autouse=True)
def _reset_memory(client):
    client.delete("/api/memory/items")
    client.put(
        "/api/memory/policy",
        json={
            "enabled": True,
            "auto_capture": True,
            "auto_extract_mode": "rules",
            "review_policy": "never",
            "review_threshold": 0.6,
            "retrieval_mode": "keyword",
            "token_budget": 800,
            "max_recall": 12,
            "score_threshold": 0,
            "permission_scope": "private",
            "lifecycle_days": 180,
        },
    )
    client.put(
        "/api/memory/preferences",
        json={"enabled": True, "auto_capture": True, "token_budget": 0, "max_recall": 0},
    )
    yield
    client.delete("/api/memory/items")


def _create(client, content: str, memory_type: str, category: str = "fact", **extra):
    resp = client.post(
        "/api/memory/items",
        json={"content": content, "memory_type": memory_type, "category": category, **extra},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_four_memory_types_and_filters(client):
    samples = [
        ("我负责支付系统的稳定性", "user", "preference"),
        ("上次支付超时通过扩容连接池解决", "episodic", "fact"),
        ("平台使用 FastAPI + Vue3 架构", "semantic", "fact"),
        ("排查连接池故障：先看监控，再查慢查询", "procedural", "instruction"),
    ]
    for content, memory_type, category in samples:
        _create(client, content, memory_type, category)

    overview = client.get("/api/memory/center/overview").json()
    assert overview["by_type"]["user"] >= 1
    assert overview["by_type"]["episodic"] >= 1
    assert overview["by_type"]["semantic"] >= 1
    assert overview["by_type"]["procedural"] >= 1

    for content, memory_type, _category in samples:
        rows = client.get("/api/memory/center/items", params={"memory_type": memory_type}).json()
        assert any(row["content"] == content for row in rows["items"])


def test_merge_and_version_history(client):
    first = _create(client, "偏好使用 Python 编写运维脚本", "user", "preference")
    second = _create(client, "默认使用 Python 3.13 运行脚本", "user", "preference")

    merged = client.post(
        "/api/memory/center/items/merge",
        json={"source_ids": [first["id"], second["id"]], "content": "偏好使用 Python 3.13 编写运维脚本"},
    )
    assert merged.status_code == 200, merged.text
    target = merged.json()
    assert target["content"] == "偏好使用 Python 3.13 编写运维脚本"
    assert target["status"] == "active"

    versions = client.get(f"/api/memory/center/items/{target['id']}/versions").json()
    assert versions and any(v["change_type"] == "merge" for v in versions)

    # 编辑后再次产生版本快照
    edited = client.put(
        f"/api/memory/center/items/{target['id']}",
        json={"content": "偏好使用 Python 3.13 编写运维与数据脚本", "importance": 0.9},
    )
    assert edited.status_code == 200
    versions2 = client.get(f"/api/memory/center/items/{target['id']}/versions").json()
    assert len(versions2) > len(versions)


def test_review_flow(client):
    item = _create(client, "疑似低可信的模型推断内容", "semantic")
    pending = client.put(
        f"/api/memory/center/items/{item['id']}",
        json={"status": "pending", "review_note": "等待人工确认"},
    )
    assert pending.status_code == 200
    assert pending.json()["status"] == "pending"

    approved = client.post(
        f"/api/memory/center/items/{item['id']}/review",
        json={"action": "approve", "note": "确认有效"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "active"


def test_retrieval_token_budget_and_scope(client):
    for i in range(6):
        _create(
            client,
            f"支付系统稳定性经验第 {i} 条：" + "连接池与超时排查" * 6,
            "episodic",
            "fact",
            importance=0.8,
        )
    debug = client.get(
        "/api/memory/center/retrieval/debug",
        params={"q": "支付系统超时怎么排查", "token_budget": 120, "max_recall": 10, "threshold": 0},
    )
    assert debug.status_code == 200, debug.text
    data = debug.json()
    assert data["token_used"] <= 120
    assert len([row for row in data["items"] if row["injected"]]) >= 1
    assert data["log_id"]

    logs = client.get("/api/memory/center/retrieval/logs").json()
    assert logs and logs[0]["query"] == "支付系统超时怎么排查"


def test_policy_and_personal_preferences_are_separate(client):
    pol = client.put("/api/memory/policy", json={"token_budget": 333, "max_recall": 6})
    assert pol.status_code == 200
    assert pol.json()["token_budget"] == 333

    pref = client.get("/api/memory/preferences").json()
    assert pref["token_budget"] == 0  # 个人偏好未被平台策略覆盖

    saved = client.put("/api/memory/preferences", json={"token_budget": 120, "max_recall": 2})
    assert saved.json()["token_budget"] == 120
    assert client.get("/api/memory/policy").json()["token_budget"] == 333


def test_async_extraction_job_idempotent_and_completes(client):
    from app.core import memory_extractor, memory_service

    with SessionLocal() as db:
        memory_service.update_setting(
            db, enabled=True, auto_capture=True, auto_extract_mode="rules", retrieval_mode="keyword"
        )
        text = "请记住我负责支付系统的稳定性"
        first = memory_extractor.queue_extraction(
            db, user_id="admin", text=text, session_id="sid-1", message_id="mid-1"
        )
        second = memory_extractor.queue_extraction(
            db, user_id="admin", text=text, session_id="sid-1", message_id="mid-1"
        )
        assert first is not None and second is not None
        assert first.id == second.id

        # 直接执行任务，验证规则提取、入库与任务状态（不依赖外部模型）
        job = MemoryExtractionJob(
            job_key="test-job-manual",
            user_id="admin",
            text=text,
            status="pending",
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        job_id = job.id

    asyncio.run(memory_extractor.process_job(job_id))
    with SessionLocal() as db:
        job = db.get(MemoryExtractionJob, job_id)
        assert job is not None and job.status == "done", job.error if job else "missing"
        items = memory_service.list_items(db, "admin")
        assert any("支付系统" in item.content for item in items)
