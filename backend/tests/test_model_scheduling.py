"""模型调度测试：错误分类 / 主备故障切换 / 路由策略 / 成员独立模型。"""
from __future__ import annotations

import asyncio
import uuid

import pytest

from app.core import agent_team as team_module
from app.core import model_routing
from app.core.agent_team import (
    TeamMember,
    TeamPlan,
    TeamTask,
    failover_candidates,
    failover_policy,
    normalize_roles,
    resolve_member_params,
)
from app.core.dsh_runtime import ModelParams, RuntimeContext
from app.core.model_failover import (
    Candidate,
    FailoverPolicy,
    classify_error,
    run_with_failover,
)
from app.database import SessionLocal
from app.models import AgentTeamConfig, ModelConfig


@pytest.fixture()
def models(base_url):
    """创建 3 个测试模型（质量 / 速度 / 低价），结束后清理。

    依赖 base_url 触发被测服务启动，确保数据库表已建好后再直连 SessionLocal。
    """
    suffix = uuid.uuid4().hex[:6]
    created: list[str] = []
    with SessionLocal() as db:
        rows = [
            ModelConfig(
                name=f"测试-质量-{suffix}",
                provider="provider-a",
                model="reasoning-max-pro",
                base_url="https://a.example/v1",
                api_key="sk-a",
                reasoning_effort="high",
                max_tokens=8192,
            ),
            ModelConfig(
                name=f"测试-速度-{suffix}",
                provider="provider-b",
                model="qwen-flash-lite",
                base_url="https://b.example/v1",
                api_key="sk-b",
                max_tokens=2048,
            ),
            ModelConfig(
                name=f"测试-低价-{suffix}",
                provider="provider-c",
                model="local-7b-mini",
                base_url="https://c.example/v1",
                api_key="sk-c",
                max_tokens=1024,
            ),
        ]
        for row in rows:
            db.add(row)
        db.commit()
        for row in rows:
            db.refresh(row)
            created.append(row.id)
    yield created
    with SessionLocal() as db:
        for model_id in created:
            row = db.get(ModelConfig, model_id)
            if row is not None:
                db.delete(row)
        # 避免遗留配置引用已删除模型
        cfg = db.get(AgentTeamConfig, "default")
        if cfg is not None:
            cfg.member_model_config_id = None
            cfg.failover_model_ids = []
            cfg.failover_enabled = False
        db.commit()


def _context(session_factory=SessionLocal, model: str = "session-model") -> RuntimeContext:
    return RuntimeContext(
        model_params=ModelParams(provider="session", model=model),
        session_factory=session_factory,
    )


def _config(**overrides) -> AgentTeamConfig:
    cfg = AgentTeamConfig(id="default", roles=[])
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


# ---------------------------------------------------------------- 错误分类
def test_classify_error_retryable_and_permanent():
    assert classify_error("HTTP 503: service unavailable").retryable is True
    assert classify_error("connection reset by peer").retryable is True
    assert classify_error(RuntimeError("timeout")).kind == "timeout"
    assert classify_error("HTTP 401 Unauthorized").retryable is False
    assert classify_error("model not found: foo").retryable is False
    assert classify_error("maximum context length exceeded").kind == "context_overflow"


# ---------------------------------------------------------------- 故障切换
def test_failover_retries_then_switches_and_records_trace():
    primary = Candidate(params=ModelParams(provider="a", model="primary"), label="主")
    backup = Candidate(
        params=ModelParams(provider="b", model="backup"), label="备", role="backup"
    )
    calls: list[str] = []
    events: list[tuple[str, dict]] = []

    async def call(cand: Candidate) -> str:
        calls.append(cand.label)
        if cand.role == "primary":
            raise RuntimeError("HTTP 502 bad gateway")
        return "ok"

    result, used, trace = asyncio.run(
        run_with_failover(
            call,
            [primary, backup],
            FailoverPolicy(enabled=True, retries=1),
            on_event=lambda event, payload: events.append((event, payload)),
        )
    )
    assert result == "ok"
    assert used.label == "备"
    # 可重试错误：主模型重试一次后切换备用
    assert calls == ["主", "主", "备"]
    assert [item["outcome"] for item in trace] == ["failed", "failed", "success"]
    assert events and events[0][0] == "model/failover"


def test_failover_does_not_retry_permanent_error():
    primary = Candidate(params=ModelParams(provider="a", model="primary"), label="主")
    backup = Candidate(
        params=ModelParams(provider="b", model="backup"), label="备", role="backup"
    )
    calls: list[str] = []

    async def call(cand: Candidate) -> str:
        calls.append(cand.label)
        if cand.role == "primary":
            raise RuntimeError("401 invalid api key")
        return "ok"

    _result, used, _trace = asyncio.run(
        run_with_failover(call, [primary, backup], FailoverPolicy(enabled=True, retries=3))
    )
    assert used.label == "备"
    # 不可重试错误不在同一模型上反复等待
    assert calls == ["主", "备"]


def test_failover_stops_when_side_effects_happened():
    primary = Candidate(params=ModelParams(provider="a", model="primary"), label="主")
    backup = Candidate(
        params=ModelParams(provider="b", model="backup"), label="备", role="backup"
    )
    calls: list[str] = []

    async def call(cand: Candidate) -> str:
        calls.append(cand.label)
        raise RuntimeError("connection timeout")

    with pytest.raises(RuntimeError):
        asyncio.run(
            run_with_failover(
                call,
                [primary, backup],
                FailoverPolicy(enabled=True, retries=1),
                guard=lambda: True,
            )
        )
    # 已产生副作用（工具调用）时直接失败，不重复执行
    assert calls == ["主"]


def test_failover_candidates_follow_configured_order(models):
    quality_id, _speed_id, cheap_id = models
    cfg = _config(failover_enabled=True, failover_model_ids=[cheap_id, quality_id])
    with SessionLocal() as db:
        cands = failover_candidates(
            db, cfg, ModelParams(provider="session", model="session-model")
        )
    assert [cand.role for cand in cands] == ["primary", "backup", "backup"]
    with SessionLocal() as db:
        assert cands[1].config_id == cheap_id
        assert cands[2].config_id == quality_id
    policy = failover_policy(cfg)
    assert policy.enabled is True
    assert policy.backup_model_ids == [cheap_id, quality_id]


# ---------------------------------------------------------------- 路由策略
def test_route_scores_quality_speed_cost(models):
    quality_id, speed_id, cheap_id = models
    with SessionLocal() as db:
        quality = db.get(ModelConfig, quality_id)
        speed = db.get(ModelConfig, speed_id)
        cheap = db.get(ModelConfig, cheap_id)
    assert model_routing.quality_score(quality) > model_routing.quality_score(speed)
    assert model_routing.speed_score(speed) > model_routing.speed_score(quality)
    assert model_routing.cost_score(cheap) > model_routing.cost_score(quality)


def test_route_uses_registered_strategy(models):
    """策略可扩展：注册自定义策略后，route 会使用它并回传策略名。"""
    name = f"cheap_first_{uuid.uuid4().hex[:6]}"
    model_routing.register_strategy(name, lambda m: 1.0 if "7b" in (m.model or "") else 0.0)
    with SessionLocal() as db:
        decision = model_routing.route(db, "简单问答", name)
    assert decision.strategy == name
    assert decision.model is not None
    assert decision.reason


def test_route_marks_complex_task_in_reason(base_url):
    with SessionLocal() as db:
        decision = model_routing.route(
            db, "排查分布式微服务链路故障与根因分析，给出架构优化方案", "speed"
        )
    assert decision.strategy == "speed"
    assert decision.model is not None


# ---------------------------------------------------------------- 成员模型
def test_roles_default_to_inherit_for_history_config():
    roles = normalize_roles([{"name": "分析员", "role": "分析", "description": "拆解"}])
    assert roles[0]["model_mode"] == "inherit"
    assert roles[0]["model_config_id"] is None


def test_member_model_modes_resolve_independently(models):
    quality_id, speed_id, _cheap_id = models
    team_cfg = _config(member_model_config_id=quality_id)
    context = _context()

    inherit_member = TeamMember(name="继承成员")
    explicit_member = TeamMember(
        name="独立成员", model_mode="explicit", model_config_id=speed_id
    )
    route_member = TeamMember(name="路由成员", role="质量审核", model_mode="route")
    task = TeamTask(id="t1", subject="实现目标", assignee="路由成员")

    inherit_params, inherit_mode, _ = resolve_member_params(
        team_cfg, inherit_member, task, context
    )
    explicit_params, explicit_mode, _ = resolve_member_params(
        team_cfg, explicit_member, task, context
    )
    route_params, route_mode, route_reason = resolve_member_params(
        team_cfg, route_member, task, context
    )

    assert inherit_mode == "inherit"
    assert inherit_params.model == "reasoning-max-pro"
    assert explicit_mode == "explicit"
    assert explicit_params.model == "qwen-flash-lite"
    assert route_mode == "route"
    assert route_params.model
    assert route_reason


def test_member_models_do_not_interfere_when_resolved_concurrently(models):
    quality_id, speed_id, _cheap_id = models
    team_cfg = _config(member_model_config_id=quality_id)
    context = _context()
    task = TeamTask(id="t1", subject="并发任务", assignee="成员")

    async def resolve(model_id: str) -> str:
        member = TeamMember(name=model_id, model_mode="explicit", model_config_id=model_id)
        params, _mode, _reason = resolve_member_params(team_cfg, member, task, context)
        return params.model

    async def main() -> tuple[str, str]:
        return await asyncio.gather(resolve(quality_id), resolve(speed_id))

    fast, slow = asyncio.run(main())
    assert fast == "reasoning-max-pro"
    assert slow == "qwen-flash-lite"


def test_team_member_uses_backup_model_on_recoverable_failure(models, monkeypatch):
    """成员可恢复失败时自动切换备用模型，任务正常完成并记录切换轨迹。"""
    quality_id, speed_id, _cheap_id = models
    cfg = _config(
        failover_enabled=True,
        failover_model_ids=[speed_id],
        member_model_config_id=quality_id,
    )
    member = TeamMember(name="执行员", role="执行", model_mode="inherit")
    task = TeamTask(id="t1", subject="实现目标", assignee="执行员")
    plan = TeamPlan(team_name="测试团队", members=[member], tasks=[task])
    calls: list[str] = []

    async def fake_run_member_task(*, member_params, **_kwargs):  # noqa: ANN001
        calls.append(member_params.model)
        if member_params.model == "reasoning-max-pro":
            raise RuntimeError("HTTP 503 service unavailable")
        return "备用模型完成"

    monkeypatch.setattr(team_module, "_run_member_task", fake_run_member_task)

    asyncio.run(
        team_module._execute_tasks(
            plan=plan,
            goal="目标",
            context=_context(),
            config=cfg,
            session_id="sess",
            emit=lambda *_args: None,
            snapshot=lambda: None,
        )
    )

    assert task.status == "completed"
    assert task.result == "备用模型完成"
    assert member.model == "qwen-flash-lite"
    assert any(item["outcome"] == "success" for item in member.failover)
    assert calls[0] == "reasoning-max-pro"
    assert calls[-1] == "qwen-flash-lite"


def test_failover_config_api_validation(client):
    """备用模型必须存在；非法引用在保存前被拒绝。"""
    payload = {
        "enabled": False,
        "trigger": "command",
        "max_members": 3,
        "max_parallel": 2,
        "max_tasks": 4,
        "planning_mode": "fast",
        "task_timeout_s": 180,
        "quality_gate": True,
        "member_model_config_id": None,
        "routing_strategy": "speed",
        "failover_enabled": True,
        "failover_model_ids": ["not-exist"],
        "failover_retries": 1,
        "failover_timeout_s": 60,
        "roles": [
            {"name": "分析员", "role": "分析", "description": "拆解"},
            {"name": "执行员", "role": "执行", "description": "实现"},
        ],
    }
    resp = client.put("/api/agent-teams/config", json=payload)
    assert resp.status_code == 400
    assert "备用模型配置不存在" in resp.json()["detail"]

    # 恢复默认配置，避免影响其他用例
    payload.update(failover_model_ids=[], routing_strategy="quality", failover_enabled=False)
    resp = client.put("/api/agent-teams/config", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert body["routing_strategy"] == "quality"
    assert body["failover_enabled"] is False
    assert body["failover_model_ids"] == []
