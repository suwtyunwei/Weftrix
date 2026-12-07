"""对话问题推荐：配置开关、基于知识库生成、会话归属与轮换（端到端走 HTTP）。

覆盖点：
- 全局开关默认关闭；batch_size 越界 422；
- 开关关闭 / 未绑定知识库 / 第三方库时返回空列表；
- 问答库用真实问题；文档库用标题模板 + 关键词模板；
- refresh 轮换一批、默认稳定；会话归属校验（越权 403）；匿名 401。
"""
from __future__ import annotations

import uuid

import httpx
import pytest

from conftest import BASE_URL


@pytest.fixture(autouse=True)
def _reset_config(client, monkeypatch):
    """每个用例前后恢复默认配置（关闭），避免用例间互相污染。"""
    from app.core import suggestion_service

    suggestion_service._model_cache.clear()
    body = {"enabled": False, "source": "kb", "batch_size": 5}
    client.put("/api/suggest/config", json=body)
    yield
    suggestion_service._model_cache.clear()
    client.put("/api/suggest/config", json=body)


# --------------------------------------------------------------------------- #
# 数据构造
# --------------------------------------------------------------------------- #
def _cleanup_rows(kb_id: str | None, session_ids: list[str]) -> None:
    from app.database import SessionLocal
    from app.models import ChatSession, KnowledgeBase, Preset

    with SessionLocal() as db:
        for sid in session_ids:
            sess = db.get(ChatSession, sid)
            if sess is not None:
                if sess.preset_id:
                    preset = db.get(Preset, sess.preset_id)
                    if preset is not None:
                        db.delete(preset)
                db.delete(sess)
        if kb_id:
            kb = db.get(KnowledgeBase, kb_id)
            if kb is not None:
                db.delete(kb)
        db.commit()


def _make_qa_kb(db, n: int = 4):
    from app.models import KnowledgeBase, KnowledgeQaPair

    kb = KnowledgeBase(name="运维FAQ", kb_type="qa", enabled=True, created_by="admin")
    db.add(kb)
    db.flush()
    for i in range(n):
        db.add(
            KnowledgeQaPair(
                kb_id=kb.id,
                question=f"生产环境第{i + 1}条故障处置流程是什么？",
                answer="按预案执行",
            )
        )
    db.commit()
    return kb


def _make_doc_kb(db):
    from app.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument

    kb = KnowledgeBase(name="运维文档库", kb_type="document", enabled=True, created_by="admin")
    db.add(kb)
    db.flush()
    doc = KnowledgeDocument(kb_id=kb.id, title="MySQL 运维手册", filename="mysql.pdf", status="ready")
    db.add(doc)
    db.flush()
    db.add(
        KnowledgeChunk(
            kb_id=kb.id,
            doc_id=doc.id,
            ordinal=0,
            content="MySQL 主从复制配置与延迟处理，MySQL 备份策略每天执行一次。",
        )
    )
    db.add(
        KnowledgeChunk(
            kb_id=kb.id,
            doc_id=doc.id,
            ordinal=1,
            content="Prometheus 采集 MySQL 指标导出器配置说明。",
        )
    )
    db.commit()
    return kb


def _make_session(
    db, kb_id: str | None, username: str = "admin", *, dataset_name: str | None = None,
    suggest_enabled: bool = True,
):
    from app.models import ChatSession, Preset

    preset = Preset(
        name=f"suggest-preset-{uuid.uuid4().hex[:8]}",
        system_prompt="",
        kb_dataset_id=kb_id,
        kb_dataset_name=dataset_name,
        suggest_enabled=suggest_enabled,
    )
    db.add(preset)
    db.flush()
    session = ChatSession(
        id=uuid.uuid4().hex, title="推荐测试", user_id=username, preset_id=preset.id
    )
    db.add(session)
    db.commit()
    return session.id


# --------------------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------------------- #
def test_config_default_disabled(client):
    cfg = client.get("/api/suggest/config").json()
    assert cfg["enabled"] is False
    assert cfg["batch_size"] == 5


def test_config_toggle_and_bounds(client):
    resp = client.put("/api/suggest/config", json={"enabled": True, "batch_size": 6, "source": "model"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["enabled"] is True
    assert body["batch_size"] == 6
    assert body["source"] == "model"

    # 越界值应被 422 拦截（schema 层 3~8）
    assert client.put("/api/suggest/config", json={"batch_size": 2}).status_code == 422
    assert client.put("/api/suggest/config", json={"batch_size": 9}).status_code == 422
    # 非法来源 422
    assert client.put("/api/suggest/config", json={"source": "magic"}).status_code == 422
    # 合法来源切换
    assert client.put("/api/suggest/config", json={"source": "kb"}).status_code == 200


def test_suggest_api_auth_required(base_url):
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        assert anon.get("/api/suggest/config").status_code == 401
        assert anon.get("/api/suggest/questions", params={"session_id": "x"}).status_code == 401


# --------------------------------------------------------------------------- #
# 生成
# --------------------------------------------------------------------------- #
def test_questions_disabled_returns_empty(client):
    from app.database import SessionLocal

    with SessionLocal() as db:
        kb = _make_qa_kb(db)
        sid = _make_session(db, kb.id)
        try:
            resp = client.get("/api/suggest/questions", params={"session_id": sid})
            assert resp.status_code == 200
            body = resp.json()
            assert body["enabled"] is False
            assert body["items"] == []
        finally:
            _cleanup_rows(kb.id, [sid])


def test_questions_from_qa_kb(client):
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True}).status_code == 200
    with SessionLocal() as db:
        kb = _make_qa_kb(db, n=4)
        sid = _make_session(db, kb.id)
        try:
            body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert body["enabled"] is True
            assert body["kb_name"] == "运维FAQ"
            assert 1 <= len(body["items"]) <= 4
            assert all(item["source"] == "qa" for item in body["items"])
            questions = {item["question"] for item in body["items"]}
            assert any("故障处置流程" in q for q in questions)
        finally:
            _cleanup_rows(kb.id, [sid])


def test_questions_from_doc_kb_templates_and_keywords(client):
    """文档库：标题模板 + 切片关键词模板；service 层直接断言候选池完整性。"""
    from app.core import suggestion_service
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True}).status_code == 200
    with SessionLocal() as db:
        kb = _make_doc_kb(db)
        try:
            items = suggestion_service.generate_for_kb(db, kb, seed=0, limit=50)
            assert any("《MySQL 运维手册》" in item["question"] for item in items)
            assert any(item["source"] == "doc" for item in items)
            assert any(item["source"] == "keyword" for item in items)
            # 高频关键词应被提取出来（mysql 出现多次）
            assert any("mysql" in item["question"].lower() for item in items)

            # 绑定文档库的会话走 API 也应返回非空推荐
            sid = _make_session(db, kb.id)
            body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert body["enabled"] is True
            assert body["items"]
            _cleanup_rows(kb.id, [sid])
        finally:
            _cleanup_rows(kb.id, [])


def test_questions_stable_by_default_and_rotate_on_refresh(client):
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True, "batch_size": 3}).status_code == 200
    with SessionLocal() as db:
        kb = _make_qa_kb(db, n=10)
        sid = _make_session(db, kb.id)
        try:
            url = "/api/suggest/questions"
            first = client.get(url, params={"session_id": sid}).json()["items"]
            second = client.get(url, params={"session_id": sid}).json()["items"]
            # 不带 refresh：同一会话两次请求结果稳定（便于前端缓存与回归）
            assert [x["question"] for x in first] == [x["question"] for x in second]

            # refresh=True：多刷几批应出现不同组合
            batches = {tuple(x["question"] for x in first)}
            for _ in range(4):
                items = client.get(url, params={"session_id": sid, "refresh": True}).json()["items"]
                assert len(items) == 3
                batches.add(tuple(x["question"] for x in items))
            assert len(batches) >= 2
        finally:
            _cleanup_rows(kb.id, [sid])


def test_questions_empty_without_kb_or_third_party(client):
    """kb 来源：未绑定知识库 / 第三方库返回空。"""
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True, "source": "kb"}).status_code == 200
    with SessionLocal() as db:
        sids = [
            _make_session(db, None),  # 未绑定知识库
            _make_session(db, "tp:not-exists", dataset_name="外部库"),  # 第三方库
        ]
        try:
            for sid in sids:
                body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
                assert body["items"] == []
        finally:
            _cleanup_rows(None, sids)


def test_model_source_without_kb_uses_context(client, monkeypatch):
    """model 来源：未绑定知识库时基于对话上下文生成（不再强制依赖知识库）。"""
    from app.core import suggestion_service
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True, "source": "model"}).status_code == 200

    captured: dict = {}

    async def _fake(db, kb, n, *, history=None):
        captured["kb"] = kb
        captured["history"] = history
        return [
            "基于上下文的问题一？",
            "基于上下文的问题二？",
            "基于上下文的问题三？",
        ]

    monkeypatch.setattr(suggestion_service, "_call_model", _fake)
    with SessionLocal() as db:
        # 未绑定知识库的预设
        sid = _make_session(db, None)
        try:
            body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert body["enabled"] is True
            assert len(body["items"]) == 3
            assert all(item["source"] == "model" for item in body["items"])
            assert any("上下文" in item["question"] for item in body["items"])
            # kb=None、API 层传入会话历史
            assert captured["kb"] is None
            assert isinstance(captured["history"], list)
        finally:
            _cleanup_rows(None, [sid])


def test_model_source_kb_missing_falls_to_empty_without_rules(client, monkeypatch):
    """model 来源：绑定的知识库已删除且模型生成失败 → 无回退对象，返回空。"""
    from app.core import suggestion_service
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True, "source": "model"}).status_code == 200

    async def _empty(db, kb, n, *, history=None):
        return []

    monkeypatch.setattr(suggestion_service, "_call_model", _empty)
    with SessionLocal() as db:
        # dataset_id 指向不存在的库（kb 解析为 None）
        sid = _make_session(db, "ghost-kb-id", dataset_name="幽灵库")
        try:
            body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert body["items"] == []
        finally:
            _cleanup_rows(None, [sid])


def test_questions_empty_when_kb_disabled(client):
    from app.database import SessionLocal
    from app.models import KnowledgeBase

    assert client.put("/api/suggest/config", json={"enabled": True}).status_code == 200
    with SessionLocal() as db:
        kb = _make_qa_kb(db)
        kb.enabled = False
        db.commit()
        sid = _make_session(db, kb.id)
        try:
            body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert body["items"] == []
        finally:
            _cleanup_rows(kb.id, [sid])


def test_questions_hidden_when_preset_disabled(client):
    """预设未启用推荐（suggest_enabled=False）时不返回推荐。"""
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True}).status_code == 200
    with SessionLocal() as db:
        kb = _make_qa_kb(db)
        sid = _make_session(db, kb.id, suggest_enabled=False)
        try:
            body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert body["enabled"] is False
            assert body["items"] == []
        finally:
            _cleanup_rows(kb.id, [sid])


def test_questions_from_model_source(client, monkeypatch):
    """model 来源：调模型生成（monkeypatch 掉真实 HTTP 调用），并验证回退。"""
    from app.core import suggestion_service
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True, "source": "model"}).status_code == 200

    async def _fake_call_model(db, kb, n, *, history=None):
        return [
            "模型生成的运虳问题一？",
            "模型生成的运虳问题二？",
            "模型生成的运虳问题三？",
            "模型生成的运虳问题四？",
            "模型生成的运虳问题五？",
        ]

    monkeypatch.setattr(suggestion_service, "_call_model", _fake_call_model)
    with SessionLocal() as db:
        kb = _make_doc_kb(db)
        sid = _make_session(db, kb.id)
        try:
            body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert body["enabled"] is True
            assert 1 <= len(body["items"]) <= 5
            assert all(item["source"] == "model" for item in body["items"])

            # 第二次请求命中缓存（_call_model 不再被调用）
            calls = {"n": 0}

            async def _counting(db, kb, n, *, history=None):
                calls["n"] += 1
                return []

            monkeypatch.setattr(suggestion_service, "_call_model", _counting)
            body2 = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert calls["n"] == 0
            assert body2["items"]
        finally:
            _cleanup_rows(kb.id, [sid])


def test_model_source_falls_back_to_rules(client, monkeypatch):
    """模型生成失败/无模型时自动回退规则生成。"""
    from app.core import suggestion_service
    from app.database import SessionLocal

    assert client.put("/api/suggest/config", json={"enabled": True, "source": "model"}).status_code == 200

    async def _empty(db, kb, n, *, history=None):
        return []

    monkeypatch.setattr(suggestion_service, "_call_model", _empty)
    with SessionLocal() as db:
        kb = _make_doc_kb(db)
        sid = _make_session(db, kb.id)
        try:
            body = client.get("/api/suggest/questions", params={"session_id": sid}).json()
            assert body["enabled"] is True
            assert body["items"]
            assert all(item["source"] in ("doc", "keyword") for item in body["items"])
        finally:
            _cleanup_rows(kb.id, [sid])


# --------------------------------------------------------------------------- #
# 会话归属与权限
# --------------------------------------------------------------------------- #
def test_questions_session_isolation(client):
    from app.database import SessionLocal

    from test_sessions_isolation import _client_for

    assert client.put("/api/suggest/config", json={"enabled": True}).status_code == 200
    with SessionLocal() as db:
        kb = _make_qa_kb(db)
        admin_sid = _make_session(db, kb.id, "admin")
        bob_sid = _make_session(db, kb.id, "bob")
        try:
            # bob 不能读 admin 的会话推荐
            assert (
                _client_for("bob").get("/api/suggest/questions", params={"session_id": admin_sid}).status_code
                == 403
            )
            # bob 读自己的会话正常
            body = _client_for("bob").get(
                "/api/suggest/questions", params={"session_id": bob_sid}
            ).json()
            assert body["enabled"] is True and body["items"]

            # 改配置需要 knowledge_base.manage 权限：admin 可以，bob 不行
            assert client.put("/api/suggest/config", json={"batch_size": 4}).status_code == 200
            assert (
                _client_for("bob").put("/api/suggest/config", json={"batch_size": 4}).status_code
                == 403
            )
        finally:
            _cleanup_rows(kb.id, [admin_sid, bob_sid])
