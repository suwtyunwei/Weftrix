"""多 Agent 协作测试：配置校验 / 规划 / 触发 / 调度 / 失败传播 / 端到端 SSE。"""
from __future__ import annotations

import asyncio
import json
import uuid

import pytest

from app.core import agent_team as team
from app.core.dsh_runtime import ModelParams, RuntimeContext


def _config_payload(**overrides) -> dict:
    payload = {
        "enabled": False,
        "trigger": "command",
        "max_members": 4,
        "max_parallel": 2,
        "max_tasks": 8,
        "planning_mode": "template",
        "task_timeout_s": 180,
        "quality_gate": True,
        "member_model_config_id": None,
        "roles": [],
    }
    payload.update(overrides)
    return payload


def _set_config(client, **overrides) -> dict:
    resp = client.put("/api/agent-teams/config", json=_config_payload(**overrides))
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture(autouse=True)
def reset_team_config(client):
    """每个用例前恢复默认关闭；结束后再关闭，避免影响其他测试文件。"""
    _set_config(client)
    yield
    _set_config(client)


def _create_session(client, title="团队测试") -> str:
    resp = client.post("/api/sessions", json={"title": title})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _collect_sse(client, session_id: str, run_id: str) -> list[dict]:
    events = []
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
    return events


def _run(client, session_id: str, text: str) -> list[dict]:
    resp = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": text})
    assert resp.status_code == 201, resp.text
    return _collect_sse(client, session_id, resp.json()["run_id"])


# ---------------------------------------------------------------- 配置接口
def test_config_defaults_and_validation(client):
    resp = client.get("/api/agent-teams/config")
    assert resp.status_code == 200
    body = resp.json()
    assert body["enabled"] is False
    assert body["trigger"] == "command"
    assert body["quality_gate"] is True
    assert len(body["roles"]) >= 3
    assert body["roles"][0]["name"] == "分析员"

    # 越界参数被拒绝
    bad = _config_payload(max_members=1)
    assert client.put("/api/agent-teams/config", json=bad).status_code == 422
    bad = _config_payload(max_tasks=0)
    assert client.put("/api/agent-teams/config", json=bad).status_code == 422

    # 未知成员模型被拒绝
    assert (
        client.put(
            "/api/agent-teams/config",
            json=_config_payload(member_model_config_id="not-exists"),
        ).status_code
        == 400
    )

    saved = _set_config(
        client,
        enabled=True,
        trigger="always",
        max_members=5,
        max_parallel=3,
        max_tasks=10,
        planning_mode="auto",
        task_timeout_s=60,
        quality_gate=False,
        roles=[
            {"name": "诊断员", "role": "故障诊断", "description": "定位根因"},
            {"name": "处置员", "role": "执行修复", "description": "执行变更"},
        ],
    )
    assert saved["enabled"] is True
    assert saved["trigger"] == "always"
    assert saved["quality_gate"] is False
    assert [role["name"] for role in saved["roles"]] == ["诊断员", "处置员"]
    again = client.get("/api/agent-teams/config").json()
    assert again["max_parallel"] == 3
    assert again["planning_mode"] == "auto"
    assert again["quality_gate"] is False


def _set_plugin_enabled(enabled: bool) -> None:
    from app.database import SessionLocal
    from app.models import Plugin

    with SessionLocal() as db:
        row = db.query(Plugin).filter(Plugin.key == "dsh-agent-teams").first()
        assert row is not None
        row.enabled = enabled
        db.commit()


def test_config_switch_syncs_plugin(client):
    """设置页开关与插件启停同步：保存开启即启用插件，保存关闭即停用插件。"""
    _set_plugin_enabled(False)
    try:
        assert client.get("/api/agent-teams/config").json()["plugin_enabled"] is False
        # 插件关闭时仍可保存：保存开启会同步启用插件
        saved = client.put(
            "/api/agent-teams/config", json=_config_payload(enabled=True)
        ).json()
        assert saved["enabled"] is True
        assert saved["plugin_enabled"] is True
        assert _plugin_enabled() is True
        # 反向：插件页停用后，配置开关同步为关闭
        plugin = next(
            p for p in client.get("/api/plugins").json() if p["key"] == "dsh-agent-teams"
        )
        assert plugin["enabled"] is True
        client.post(f"/api/plugins/{plugin['id']}/toggle")
        assert client.get("/api/agent-teams/config").json()["enabled"] is False
        assert _plugin_enabled() is False
        # 插件页启用后，配置开关同步为开启
        client.post(f"/api/plugins/{plugin['id']}/toggle")
        assert client.get("/api/agent-teams/config").json()["enabled"] is True
    finally:
        _set_plugin_enabled(True)


def _plugin_enabled() -> bool:
    from app.database import SessionLocal
    from app.models import Plugin

    with SessionLocal() as db:
        row = db.query(Plugin).filter(Plugin.key == "dsh-agent-teams").first()
        assert row is not None
        return bool(row.enabled)


def test_disabled_plugin_blocks_team_runtime(client):
    """插件停用后，即使配置已开启、消息带 /team，也回退单 Agent。"""
    _set_config(client, enabled=True, trigger="always", planning_mode="template")
    _set_plugin_enabled(False)
    try:
        session_id = _create_session(client, "插件关闭回退")
        events = _run(client, session_id, "/team 排查 Redis 内存突增")
        assert events[0]["payload"]["mode"] == "agent"
        assert "team/created" not in [event["event_type"] for event in events]
    finally:
        _set_plugin_enabled(True)


def test_config_requires_auth(base_url):
    import httpx

    with httpx.Client(base_url=base_url) as anon:
        assert anon.get("/api/agent-teams/config").status_code == 401


# ---------------------------------------------------------------- 规划
def test_template_plan_roles_and_dependencies():
    config = team.AgentTeamConfig(
        id="default", max_members=4, max_tasks=8, quality_gate=True, roles=[]
    )
    plan = team.build_template_plan(config, "排查数据库连接池耗尽")
    assert plan.source == "template"
    assert [member.name for member in plan.members] == ["分析员", "执行员", "审核员"]
    # 门禁开启：需求分析 → 实现 → 验证 → 审查 → 集成
    assert [task.id for task in plan.tasks] == ["t1", "t2", "t3", "t4", "t5"]
    assert [task.stage for task in plan.tasks] == [
        "analysis",
        "implementation",
        "verification",
        "review",
        "integration",
    ]
    assert [task.assignee for task in plan.tasks] == [
        "分析员",
        "执行员",
        "审核员",
        "审核员",
        "执行员",
    ]
    assert [task.dependencies for task in plan.tasks] == [
        [],
        [],
        ["t1", "t2"],
        ["t3"],
        ["t4"],
    ]
    assert plan.tasks[1].subject.startswith("实现目标")

    # 受 max_tasks 截断时保留 t1..tN 前缀顺序
    limited = team.build_template_plan(
        team.AgentTeamConfig(
            id="default", max_members=4, max_tasks=2, quality_gate=True, roles=[]
        ),
        "目标",
    )
    assert [task.id for task in limited.tasks] == ["t1", "t2"]


def test_template_plan_quality_gate_member_variants():
    """门禁开启：2 人团队分析→实现→验证；额外成员复核挂在五阶段主链之后。"""
    two = team.build_template_plan(
        team.AgentTeamConfig(
            id="default", max_members=2, max_tasks=8, quality_gate=True, roles=[]
        ),
        "排查磁盘告警",
    )
    assert [task.id for task in two.tasks] == ["t1", "t2", "t3"]
    assert [task.stage for task in two.tasks] == [
        "analysis",
        "implementation",
        "verification",
    ]
    assert [task.assignee for task in two.tasks] == ["分析员", "执行员", "执行员"]
    assert [task.dependencies for task in two.tasks] == [[], [], ["t1", "t2"]]

    roles = [
        {"name": f"成员{i}", "role": "执行", "description": "职责"} for i in range(1, 6)
    ]
    five = team.build_template_plan(
        team.AgentTeamConfig(
            id="default", max_members=5, max_tasks=8, quality_gate=True, roles=roles
        ),
        "排查磁盘告警",
    )
    # 主链 t1..t5 不受额外成员影响，复核任务从 t6 开始
    assert [task.id for task in five.tasks] == ["t1", "t2", "t3", "t4", "t5", "t6", "t7"]
    assert [task.stage for task in five.tasks[:5]] == [
        "analysis",
        "implementation",
        "verification",
        "review",
        "integration",
    ]
    assert five.tasks[5].dependencies == ["t2"]
    assert five.tasks[6].dependencies == ["t2"]


def test_template_plan_quality_gate_disabled_keeps_three_tasks():
    """关闭门禁回到 分析→执行→审核 三任务，阶段保持 work。"""
    plan = team.build_template_plan(
        team.AgentTeamConfig(
            id="default", max_members=4, max_tasks=8, quality_gate=False, roles=[]
        ),
        "排查磁盘告警",
    )
    assert [task.id for task in plan.tasks] == ["t1", "t2", "t3"]
    assert [task.dependencies for task in plan.tasks] == [[], [], ["t1", "t2"]]
    assert all(task.stage == "work" for task in plan.tasks)


def test_gate_result_verdict():
    """门禁结论：验证/审查失败即 fail，开启且无失败即 pass，其余为空。"""

    def _tasks(verification: str = "completed", review: str = "completed") -> list:
        return [
            team.TeamTask(
                id="t1", subject="分析", assignee="分析员", stage="analysis", status="completed"
            ),
            team.TeamTask(
                id="t3",
                subject="验证",
                assignee="审核员",
                stage="verification",
                status=verification,
            ),
            team.TeamTask(
                id="t4", subject="审查", assignee="审核员", stage="review", status=review
            ),
        ]

    assert team._gate_result(_tasks(), True) == ([], "pass")
    assert team._gate_result(_tasks(verification="failed"), True) == (["t3"], "fail")
    assert team._gate_result(_tasks(review="failed"), True) == (["t4"], "fail")
    # 关闭门禁或没有门禁任务时不给结论
    assert team._gate_result(_tasks(), False) == ([], "")
    assert team._gate_result(
        [team.TeamTask(id="t1", subject="执行", assignee="执行员", status="completed")], True
    ) == ([], "")


def test_parse_model_plan_repairs_invalid_parts():
    config = team.AgentTeamConfig(id="default", max_members=4, max_tasks=8, roles=[])
    content = """
    这是规划：
    ```json
    {
      "team_name": "运维专家组",
      "members": [
        {"name": "甲", "role": "分析"},
        {"name": "乙", "role": "执行"}
      ],
      "tasks": [
        {"id": "t1", "subject": "分析", "assignee": "甲", "dependencies": []},
        {"id": "t1", "subject": "执行", "assignee": "丙", "dependencies": ["t0", "t1"]},
        {"id": "t3", "subject": "循环A", "assignee": "乙", "dependencies": ["t4"]},
        {"id": "t4", "subject": "循环B", "assignee": "乙", "dependencies": ["t3"]}
      ]
    }
    ```
    """
    plan = team.parse_model_plan(content, config)
    assert plan.team_name == "运维专家组"
    assert [member.name for member in plan.members] == ["甲", "乙"]
    # 重复 id 被修复；未知负责人回落到首位成员；未知/自依赖被移除
    ids = [task.id for task in plan.tasks]
    assert ids[1] == "t1_2"
    assert plan.tasks[1].assignee == "甲"
    # 原始依赖 "t1" 指向首个任务，归一化后仍然有效
    assert plan.tasks[1].dependencies == ["t1"]
    # 环依赖被解开
    assert plan.tasks[2].dependencies == []
    assert plan.tasks[3].dependencies == []

    with pytest.raises(ValueError):
        team.parse_model_plan("not a json", config)


def test_plan_falls_back_without_model_endpoint():
    config = team.AgentTeamConfig(
        id="default", planning_mode="auto", max_members=4, max_tasks=8, roles=[]
    )
    plan, warning = asyncio.run(team.plan_team("目标", config, ModelParams()))
    assert plan.source == "template"
    assert warning and "未配置模型端点" in warning


def test_fast_plan_skips_model_and_keeps_two_steps():
    """快速模式不调用规划模型，固定「分析→执行」两步。"""
    config = team.AgentTeamConfig(
        id="default", planning_mode="fast", max_members=4, max_tasks=8, roles=[]
    )
    # 端点故意不可达：一旦发起规划请求就会抛错回退，借此验证确实没有网络调用
    plan, warning = asyncio.run(
        team.plan_team(
            "排查数据库连接池耗尽",
            config,
            ModelParams(
                provider="custom",
                model="fast-check",
                base_url="http://127.0.0.1:9",
                api_key="k",
            ),
        )
    )
    assert warning == ""
    assert plan.source == "fast"
    assert plan.team_name == "快速协作团队"
    assert [task.id for task in plan.tasks] == ["t1", "t2"]
    # 快速模式同样并行启动：两个根任务互不依赖
    assert plan.tasks[0].dependencies == []
    assert plan.tasks[1].dependencies == []


# ---------------------------------------------------------------- 触发
def test_should_activate_team_modes():
    disabled = team.AgentTeamConfig(id="default", enabled=False, trigger="always")
    assert team.should_activate_team(disabled, "你好")[0] is False

    command = team.AgentTeamConfig(id="default", enabled=True, trigger="command")
    active, goal = team.should_activate_team(command, " /agent-teams  分析告警")
    assert active is True
    assert goal == "分析告警"
    assert team.should_activate_team(command, "普通消息")[0] is False
    # 仅命令时目标为空 → 兜底目标
    active, goal = team.should_activate_team(command, "/team")
    assert active is True and goal

    always = team.AgentTeamConfig(id="default", enabled=True, trigger="always")
    assert team.should_activate_team(always, "你好") == (True, "你好")


def test_should_activate_team_forced_by_toggle():
    """前端「团队协作」开关：无 /team 前缀也触发，带前缀时自动剥离。"""
    command = team.AgentTeamConfig(id="default", enabled=True, trigger="command")
    assert team.should_activate_team(command, "分析今天的告警", forced=True) == (
        True,
        "分析今天的告警",
    )
    assert team.should_activate_team(command, "/team 分析告警", forced=True) == (
        True,
        "分析告警",
    )
    # 没写目标时使用兜底目标
    active, goal = team.should_activate_team(command, "  ", forced=True)
    assert active is True and goal

    # 全局未开启协作时，开关也不生效
    disabled = team.AgentTeamConfig(id="default", enabled=False, trigger="command")
    assert team.should_activate_team(disabled, "分析告警", forced=True) == (False, "分析告警")


# ---------------------------------------------------------------- 调度
def _context() -> RuntimeContext:
    return RuntimeContext(
        model_params=ModelParams(), system_prompt="你是运维助手", thinking=False
    )


def _team_config(**overrides) -> team.AgentTeamConfig:
    values = dict(
        id="default",
        enabled=True,
        trigger="always",
        max_members=4,
        max_parallel=3,
        max_tasks=8,
        planning_mode="template",
        task_timeout_s=30,
        quality_gate=True,
        roles=[],
    )
    values.update(overrides)
    return team.AgentTeamConfig(**values)


def test_run_team_orders_dependencies_and_returns_state(monkeypatch):
    calls: list[str] = []

    async def fake_member_task(**kwargs):
        task = kwargs["task"]
        calls.append(task.id)
        return f"产出-{task.id}"

    monkeypatch.setattr(team, "_run_member_task", fake_member_task)
    events: list[str] = []
    outcome = asyncio.run(
        team.run_team(
            "sess",
            "run",
            [{"type": "text", "text": "排查磁盘告警"}],
            _context(),
            _team_config(),
            lambda event_type, payload: events.append(event_type),
        )
    )
    # 门禁主链：t1/t2 并行，t3 等待两者，随后 t4 → t5
    assert set(calls[:2]) == {"t1", "t2"}
    assert calls[2:] == ["t3", "t4", "t5"]
    assert [task["status"] for task in outcome.team_state["tasks"]] == [
        "completed",
        "completed",
        "completed",
        "completed",
        "completed",
    ]
    assert outcome.team_state["phase"] == "completed"
    assert outcome.team_state["verdict"] == "pass"
    assert outcome.team_state["gate_failures"] == []
    assert outcome.final_response
    for event_type in ("team/created", "team/status", "task/update", "team/snapshot"):
        assert event_type in events
    # 全景快照包含成员、阶段与依赖
    assert outcome.team_state["members"][1]["status"] == "completed"
    assert outcome.team_state["tasks"][1]["dependencies"] == []
    assert outcome.team_state["tasks"][0]["stage"] == "analysis"


def test_independent_tasks_run_concurrently(monkeypatch):
    """无依赖的根任务必须并行执行：t1 与 t2 同时在跑。"""
    active = 0
    peak = 0

    async def fake_member_task(**kwargs):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.2)
            return f"产出-{kwargs['task'].id}"
        finally:
            active -= 1

    monkeypatch.setattr(team, "_run_member_task", fake_member_task)
    config = _team_config()
    config.max_parallel = 2
    asyncio.run(
        team.run_team(
            "sess",
            "run",
            [{"type": "text", "text": "排查磁盘告警"}],
            _context(),
            config,
            lambda event_type, payload: None,
        )
    )
    assert peak >= 2


def test_dependency_outputs_are_injected():
    tasks = {
        "t1": team.TeamTask(
            id="t1", subject="分析", assignee="分析员", status="completed", result="分析结论：连接池耗尽"
        ),
        "t2": team.TeamTask(
            id="t2", subject="执行", assignee="执行员", dependencies=["t1"]
        ),
    }
    text = team._collect_dependency_outputs(tasks, tasks["t2"])
    assert "t1" in text
    assert "连接池耗尽" in text


def test_run_team_partial_failure_skips_dependents(monkeypatch):
    calls: list[str] = []

    async def failing_member_task(**kwargs):
        task = kwargs["task"]
        calls.append(task.id)
        if task.id == "t1":
            raise RuntimeError("模拟失败")
        return f"产出-{task.id}"

    monkeypatch.setattr(team, "_run_member_task", failing_member_task)
    outcome = asyncio.run(
        team.run_team(
            "sess",
            "run",
            [{"type": "text", "text": "目标"}],
            _context(),
            _team_config(),
            lambda event_type, payload: None,
        )
    )
    statuses = {task["id"]: task["status"] for task in outcome.team_state["tasks"]}
    # 失败任务重试一次 → 共调用 2 次；并行分支继续执行，仅依赖它的下游任务跳过
    assert calls.count("t1") == 2
    assert statuses["t1"] == "failed"
    assert statuses["t2"] == "completed"
    assert statuses["t3"] == "skipped"
    assert statuses["t4"] == "skipped"
    assert statuses["t5"] == "skipped"
    # 并行分支有一支成功时团队仍算完成，但门禁链下游全部跳过
    assert outcome.team_state["phase"] == "completed"
    assert outcome.final_response  # 无成功任务也要给出可读兜底


def test_run_team_task_infra_error_isolated(monkeypatch):
    """单个任务的基础设施异常只让它自己失败，兄弟任务继续、下游按依赖跳过。"""

    async def fast_member_task(**kwargs):
        return f"产出-{kwargs['task'].id}"

    def flaky_emit(event_type, payload):
        # 模拟事件落库 / 状态同步在 t1 上抛错
        if event_type == "task/update" and payload.get("task_id") == "t1":
            raise RuntimeError("模拟事件落库失败")

    monkeypatch.setattr(team, "_run_member_task", fast_member_task)
    outcome = asyncio.run(
        team.run_team(
            "sess",
            "run",
            [{"type": "text", "text": "目标"}],
            _context(),
            _team_config(),
            flaky_emit,
        )
    )
    tasks = {task["id"]: task for task in outcome.team_state["tasks"]}
    assert tasks["t1"]["status"] == "failed"
    assert "执行异常" in tasks["t1"]["error"]
    # 无依赖的兄弟任务不受影响
    assert tasks["t2"]["status"] == "completed"
    assert tasks["t3"]["status"] == "skipped"
    assert tasks["t4"]["status"] == "skipped"
    assert tasks["t5"]["status"] == "skipped"
    assert outcome.final_response


def test_run_team_task_timeout(monkeypatch):
    calls: list[str] = []

    async def slow_member_task(**kwargs):
        calls.append(kwargs["task"].id)
        await asyncio.sleep(1.5)
        return "迟到结果"

    monkeypatch.setattr(team, "_run_member_task", slow_member_task)
    outcome = asyncio.run(
        team.run_team(
            "sess",
            "run",
            [{"type": "text", "text": "目标"}],
            _context(),
            _team_config(task_timeout_s=1),
            lambda event_type, payload: None,
        )
    )
    # 超时不做重试；两个根任务并行超时，依赖它们的下游全部跳过
    assert sorted(calls) == ["t1", "t2"]
    assert outcome.team_state["tasks"][0]["status"] == "failed"
    assert "超时" in outcome.team_state["tasks"][0]["error"]
    assert outcome.team_state["tasks"][1]["status"] == "failed"
    assert outcome.team_state["tasks"][2]["status"] == "skipped"
    assert outcome.team_state["tasks"][3]["status"] == "skipped"
    assert outcome.team_state["tasks"][4]["status"] == "skipped"


def test_run_team_verification_failure_marks_gate_fail(monkeypatch):
    """验证阶段失败时门禁结论为 fail，但团队整体状态仍按完成情况判定。"""
    calls: list[str] = []

    async def failing_verification(**kwargs):
        task = kwargs["task"]
        calls.append(task.id)
        if task.stage == "verification":
            raise RuntimeError("验证未通过")
        return f"产出-{task.id}"

    monkeypatch.setattr(team, "_run_member_task", failing_verification)
    outcome = asyncio.run(
        team.run_team(
            "sess",
            "run",
            [{"type": "text", "text": "目标"}],
            _context(),
            _team_config(),
            lambda event_type, payload: None,
        )
    )
    assert calls.count("t3") == 2  # 失败重试一次
    statuses = {task["id"]: task["status"] for task in outcome.team_state["tasks"]}
    assert statuses["t3"] == "failed"
    assert statuses["t4"] == "skipped"
    assert statuses["t5"] == "skipped"
    assert outcome.team_state["verdict"] == "fail"
    assert outcome.team_state["gate_failures"] == ["t3"]
    # 团队状态保持原逻辑：仍有完成的任务即 completed
    assert outcome.team_state["status"] == "completed"
    assert outcome.team_state["phase"] == "completed"


def test_member_uses_shared_workspace_and_passes_images(monkeypatch):
    """成员应使用主会话工作区，并把用户图片透传给成员运行时。"""
    from types import SimpleNamespace

    captured: dict = {}

    class FakeRuntime:
        def __init__(self, ctx):
            captured["ctx"] = ctx

        async def run(self, session_id, blocks, on_event):
            captured["session_id"] = session_id
            captured["blocks"] = blocks
            return SimpleNamespace(final_response="成员结果", reasoning="", finish_reason="completed")

        async def close(self):
            return None

    monkeypatch.setattr(team, "LocalHarnessRuntime", FakeRuntime)
    task = team.TeamTask(id="t1", subject="分析图片", assignee="分析员")
    member = team.TeamMember(name="分析员", role="需求分析")
    asyncio.run(
        team._run_member_task(
            member=member,
            task=task,
            goal="目标",
            tasks_by_id={},
            context=_context(),
            member_params=ModelParams(),
            session_id="sess",
            emit=lambda event_type, payload: None,
            blocks=[{"type": "image", "data": "base64", "mimeType": "image/png"}],
        )
    )
    assert captured["ctx"].workspace_dir == team.workspace_display("sess", None)
    assert captured["session_id"] == "sess:team:分析员"
    assert any(block.get("type") == "image" for block in captured["blocks"])


def test_wrap_member_emit_routes_events():
    """成员文本/工具事件改名并带成员标记；user/ask 保持原事件名。"""
    events: list[tuple[str, dict]] = []
    member = team.TeamMember(name="分析员")
    emit = team._wrap_member_emit(member, lambda event_type, payload: events.append((event_type, payload)))

    emit("message/delta", {"text": "正文"})
    emit("message/reasoning/delta", {"text": "推理"})
    emit("tool/call", {"name": "fs__read_file", "args": {}})
    emit("tool/result", {"name": "fs__read_file", "ok": True})
    emit("user/ask", {"question": "继续吗"})
    emit("message/reset", {})

    assert events[0][0] == "agent/delta"
    assert events[0][1]["kind"] == "content" and events[0][1]["member"] == "分析员"
    assert events[1][0] == "agent/delta" and events[1][1]["kind"] == "reasoning"
    assert events[2][0] == "agent/tool" and events[2][1]["phase"] == "call"
    assert events[3][0] == "agent/tool" and events[3][1]["phase"] == "result"
    assert events[4][0] == "user/ask" and events[4][1]["member"] == "分析员"
    assert events[5][0] == "agent/reset"


def test_wrap_member_emit_coalesces_deltas():
    """成员逐 token 增量按阈值合并推送，尾部文本在 flush 时补发，不丢字。"""
    events: list[tuple[str, dict]] = []
    emit = team._wrap_member_emit(
        team.TeamMember(name="甲"), lambda event_type, payload: events.append((event_type, payload))
    )
    for _ in range(20):
        emit("message/delta", {"text": "一二三四五"})
    emit("message/reasoning/delta", {"text": "推理"})
    emit.flush()

    deltas = [payload for event_type, payload in events if event_type == "agent/delta"]
    assert len(deltas) <= 4
    assert "".join(item["text"] for item in deltas if item["kind"] == "content") == "一二三四五" * 20
    assert "".join(item["text"] for item in deltas if item["kind"] == "reasoning") == "推理"


def test_max_parallel_limits_concurrency(monkeypatch):
    """max_parallel=1 时两个独立任务不会并发执行。"""
    active = 0
    peak = 0

    async def fake_member_task(**kwargs):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.2)
        active -= 1
        return f"结果-{kwargs['task'].id}"

    monkeypatch.setattr(team, "_run_member_task", fake_member_task)
    plan = team.TeamPlan(
        team_name="并发验证",
        members=[team.TeamMember(name="甲"), team.TeamMember(name="乙")],
        tasks=[
            team.TeamTask(id="x", subject="任务X", assignee="甲"),
            team.TeamTask(id="y", subject="任务Y", assignee="乙"),
        ],
    )
    asyncio.run(
        team._execute_tasks(
            plan=plan,
            goal="目标",
            context=_context(),
            config=_team_config(max_parallel=1),
            session_id="sess",
            emit=lambda event_type, payload: None,
            snapshot=lambda: None,
        )
    )
    assert peak == 1
    assert all(task.status == "completed" for task in plan.tasks)


def test_config_parameter_boundaries(client):
    """各参数边界与非法枚举均被拒绝，避免越界值进入运行时。"""
    cases = (
        {"max_members": 9},
        {"max_parallel": 0},
        {"max_parallel": 9},
        {"max_tasks": 21},
        {"task_timeout_s": 29},
        {"task_timeout_s": 1801},
        {"trigger": "sometimes"},
        {"planning_mode": "magic"},
    )
    for overrides in cases:
        resp = client.put("/api/agent-teams/config", json=_config_payload(**overrides))
        assert resp.status_code == 422, (overrides, resp.text)


def test_preview_respects_members_and_task_limits(client):
    """预览接口必须按当前配置的人数 / 任务上限拆解，而不是固定模板。"""
    _set_config(client, max_members=2, max_tasks=8, planning_mode="template")
    body = client.post(
        "/api/agent-teams/plan/preview",
        json={"goal": "排查磁盘告警", "use_model": False},
    ).json()
    assert body["source"] == "template"
    assert len(body["members"]) == 2
    # 2 人团队开启门禁：分析 → 实现 → 验证（无审查/集成）
    assert [task["id"] for task in body["tasks"]] == ["t1", "t2", "t3"]
    assert [task["stage"] for task in body["tasks"]] == [
        "analysis",
        "implementation",
        "verification",
    ]

    roles = [
        {"name": f"成员{i}", "role": "执行", "description": "职责"} for i in range(1, 6)
    ]
    _set_config(client, max_members=5, max_tasks=2, planning_mode="template", roles=roles)
    body = client.post(
        "/api/agent-teams/plan/preview",
        json={"goal": "排查磁盘告警", "use_model": False},
    ).json()
    assert [member["name"] for member in body["members"]] == [
        "成员1",
        "成员2",
        "成员3",
        "成员4",
        "成员5",
    ]
    assert len(body["tasks"]) == 2

    # 快速模式即使请求模型规划也只走两步模板，不消耗模型调用
    _set_config(client, max_members=4, max_tasks=20, planning_mode="fast")
    body = client.post(
        "/api/agent-teams/plan/preview",
        json={"goal": "排查磁盘告警", "use_model": True},
    ).json()
    assert body["source"] == "fast"
    assert [task["id"] for task in body["tasks"]] == ["t1", "t2"]


def test_custom_roles_shape_template_plan():
    """自定义角色决定模板规划的成员、负责人与依赖链；人数上限会裁剪多余角色。"""
    roles = [
        {"name": "诊断", "role": "定位根因", "description": "收集指标与日志"},
        {"name": "修复", "role": "执行处置", "description": "变更并验证"},
        {"name": "复核", "role": "风险复核", "description": "确认影响面"},
        {"name": "汇报", "role": "对外通报", "description": "整理结论"},
    ]
    plan = team.build_template_plan(
        team.AgentTeamConfig(
            id="default", max_members=4, max_tasks=8, quality_gate=True, roles=roles
        ),
        "磁盘告警",
    )
    assert [member.name for member in plan.members] == ["诊断", "修复", "复核", "汇报"]
    # 五阶段主链后追加额外成员复核任务
    assert [task.assignee for task in plan.tasks] == [
        "诊断",
        "修复",
        "复核",
        "复核",
        "修复",
        "汇报",
    ]
    assert plan.tasks[3].dependencies == ["t3"]
    assert plan.tasks[5].dependencies == ["t2"]

    trimmed = team.build_template_plan(
        team.AgentTeamConfig(
            id="default", max_members=3, max_tasks=8, quality_gate=True, roles=roles
        ),
        "磁盘告警",
    )
    assert [member.name for member in trimmed.members] == ["诊断", "修复", "复核"]
    assert [task.id for task in trimmed.tasks] == ["t1", "t2", "t3", "t4", "t5"]


def test_member_model_selection_and_fallback(client):
    """指定成员模型后成员使用该配置；配置失效时透明回退会话模型。"""
    from app.database import SessionLocal
    from app.models import ModelConfig

    with SessionLocal() as db:
        row = ModelConfig(
            name="团队测试模型",
            provider="custom",
            model="team-model",
            base_url="http://127.0.0.1:9",
            api_key="k",
            is_active=False,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        model_id = row.id

    context = RuntimeContext(model_params=ModelParams(), session_factory=SessionLocal)
    params = team.reserve_member_params(
        team.AgentTeamConfig(id="default", member_model_config_id=model_id, roles=[]), context
    )
    assert params.provider == "custom"
    assert params.model == "team-model"

    fallback = team.reserve_member_params(
        team.AgentTeamConfig(id="default", member_model_config_id="not-exists", roles=[]),
        context,
    )
    assert fallback is context.model_params


# ---------------------------------------------------------------- 端到端
def test_e2e_always_trigger_and_latest_snapshot(client):
    _set_config(client, enabled=True, trigger="always", planning_mode="template")
    session_id = _create_session(client)
    events = _run(client, session_id, "排查 Redis 内存突增并给出处置步骤")
    types = [event["event_type"] for event in events]

    assert types[0] == "run/start"
    assert events[0]["payload"]["mode"] == "team"
    assert "team/created" in types
    assert "task/update" in types
    assert "team/snapshot" in types
    assert types[-1] == "run/end"
    end_payload = events[-1]["payload"]
    assert end_payload["team"]["phase"] == "completed"
    assert all(task["status"] == "completed" for task in end_payload["team"]["tasks"])

    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assistant_text = next(
        block["text"] for block in messages[1]["content_blocks"] if block["type"] == "text"
    )
    assert assistant_text.strip()

    latest = client.get(f"/api/agent-teams/sessions/{session_id}/latest")
    assert latest.status_code == 200
    state = latest.json()["team"]
    assert state and state["session_id"] == session_id
    # 门禁开启、默认 3 名成员：分析→实现→验证→审查→集成
    assert [task["id"] for task in state["tasks"]] == ["t1", "t2", "t3", "t4", "t5"]
    assert state["verdict"] == "pass"
    assert state["gate_failures"] == []


def test_synthesize_fallback_resets_and_streams_summary(monkeypatch):
    """队长汇总失败时先发 message/reset 再流式输出拼接兜底正文。"""
    events: list[tuple[str, dict]] = []

    class BoomRuntime:
        def __init__(self, ctx):
            self.ctx = ctx

        async def run(self, *args, **kwargs):
            raise RuntimeError("汇总失败")

        async def close(self):
            return None

    monkeypatch.setattr(team, "LocalHarnessRuntime", BoomRuntime)
    tasks = [
        team.TeamTask(
            id="t1", subject="分析", assignee="分析员", status="completed", result="发现磁盘告警"
        )
    ]
    text, reasoning, finish, _captain_model = asyncio.run(
        team._synthesize(
            goal="目标",
            tasks=tasks,
            context=_context(),
            config=_team_config(),
            session_id="sess",
            emit=lambda event_type, payload: events.append((event_type, payload)),
            timeout_s=60,
        )
    )
    assert finish == "completed" and reasoning == ""
    assert "发现磁盘告警" in text
    assert events[0][0] == "message/reset"
    assert any(event_type == "message/delta" for event_type, _ in events)


def test_team_failure_falls_back_to_single_agent(client, monkeypatch):
    """团队编排异常时发 team_fallback，并回退单 Agent 正常完成本轮对话。"""
    from app.core import run_manager as rm

    async def boom(*args, **kwargs):
        raise RuntimeError("团队编排异常")

    monkeypatch.setattr(rm, "run_team", boom)
    _set_config(client, enabled=True, trigger="always", planning_mode="template")
    session_id = _create_session(client, "回退路径")
    events = _run(client, session_id, "检查平台状态")

    types = [event["event_type"] for event in events]
    assert events[0]["payload"]["mode"] == "team"
    assert "team_fallback" in types
    failed = [event for event in events if event["event_type"] == "team/status"]
    assert failed and failed[-1]["payload"]["phase"] == "failed"
    assert events[-1]["event_type"] == "run/end"
    assert events[-1]["payload"].get("team") is None

    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assistant_text = next(
        block["text"] for block in messages[1]["content_blocks"] if block["type"] == "text"
    )
    assert assistant_text.strip()


def test_e2e_command_trigger_and_disabled_path(client):
    _set_config(client, enabled=True, trigger="command", planning_mode="template")
    session_id = _create_session(client, "命令触发")
    normal_events = _run(client, session_id, "你好")
    normal_types = [event["event_type"] for event in normal_events]
    assert "team/created" not in normal_types
    assert normal_events[0]["payload"]["mode"] == "agent"

    team_events = _run(client, session_id, "/team 分析接口错误率上升原因")
    team_types = [event["event_type"] for event in team_events]
    assert team_events[0]["payload"]["mode"] == "team"
    assert "team/created" in team_types
    assert team_events[-1]["payload"]["team"]["goal"] == "分析接口错误率上升原因"

    # 关闭开关后完全走单 Agent
    _set_config(client, enabled=False, trigger="always", planning_mode="template")
    session_id = _create_session(client, "关闭路径")
    events = _run(client, session_id, "关闭后普通对话")
    types = [event["event_type"] for event in events]
    assert "team/created" not in types
    assert events[0]["payload"]["mode"] == "agent"
    assert events[0]["payload"]["team_enabled"] is False


# ---------------------------------------------------------------- 取消 / 收尾
def test_run_team_cancel_persists_failed_state(monkeypatch):
    """用户停止团队运行：任务标记取消、团队终态落库，不在看板残留「运行中」。"""
    from app.database import SessionLocal
    from app.models import AgentTeamRun

    started = asyncio.Event()

    async def slow_member_task(**kwargs):
        started.set()
        await asyncio.sleep(10)
        return "迟到结果"

    monkeypatch.setattr(team, "_run_member_task", slow_member_task)
    events: list[tuple[str, dict]] = []
    context = RuntimeContext(
        model_params=ModelParams(),
        system_prompt="你是运维助手",
        thinking=False,
        session_factory=SessionLocal,
    )

    async def runner() -> None:
        task = asyncio.create_task(
            team.run_team(
                "sess-cancel",
                "run-cancel",
                [{"type": "text", "text": "排查磁盘告警"}],
                context,
                _team_config(),
                lambda event_type, payload: events.append((event_type, payload)),
            )
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(runner())

    created = [payload["team"] for event_type, payload in events if event_type == "team/created"]
    assert created, "团队运行未创建快照"
    team_id = created[0]["team_id"]
    assert events[-1][0] == "team/snapshot"
    assert events[-1][1]["team"]["phase"] == "failed"

    with SessionLocal() as db:
        row = db.get(AgentTeamRun, team_id)
        assert row is not None
        try:
            assert row.status == "failed"
            state = row.state
            assert state["phase"] == "failed" and state["status"] == "failed"
            assert state["ended_at"] and state["duration_ms"] is not None
            # 运行中的任务立即标记失败，并写明取消原因
            failed = [task for task in state["tasks"] if task["status"] == "failed"]
            assert failed and all("取消" in task["error"] for task in failed)
            # 成员状态从 working 收起，避免看板显示「执行中」
            assert all(member["status"] != "working" for member in state["members"])
        finally:
            db.delete(row)
            db.commit()


def test_reconcile_interrupted_runs_marks_stale(client):
    """服务重启后收尾遗留的 running 团队，结束时间与统计一并修正。"""
    from app.database import SessionLocal
    from app.models import AgentTeamRun

    session_id = _create_session(client, "重启收尾")
    stale_id = "teamstale001"
    done_id = "teamdone001"
    stale_state = {
        "team_id": stale_id,
        "session_id": session_id,
        "run_id": "run-stale",
        "goal": "被重启打断的团队",
        "phase": "executing",
        "status": "running",
        "members": [
            {"name": "分析员", "status": "completed", "task_id": None},
            {"name": "执行员", "status": "working", "task_id": "t2"},
        ],
        "tasks": [
            {"id": "t1", "status": "completed", "error": ""},
            {"id": "t2", "status": "in_progress", "error": ""},
            {"id": "t3", "status": "pending", "error": ""},
        ],
        "started_at": 1700000000000,
    }
    done_state = {
        "team_id": done_id,
        "session_id": session_id,
        "run_id": "run-done",
        "goal": "正常完成的团队",
        "phase": "completed",
        "status": "completed",
        "members": [],
        "tasks": [],
        "started_at": 1700000000000,
        "ended_at": 1700000001000,
    }
    with SessionLocal() as db:
        db.add(
            AgentTeamRun(
                id=stale_id,
                session_id=session_id,
                run_id="run-stale",
                goal=stale_state["goal"],
                status="running",
                state=stale_state,
            )
        )
        db.add(
            AgentTeamRun(
                id=done_id,
                session_id=session_id,
                run_id="run-done",
                goal=done_state["goal"],
                status="completed",
                state=done_state,
            )
        )
        db.commit()

    try:
        fixed = team.reconcile_interrupted_runs()
        assert fixed >= 1
        with SessionLocal() as db:
            stale = db.get(AgentTeamRun, stale_id)
            assert stale.status == "failed"
            state = stale.state
            assert state["phase"] == "failed" and state["status"] == "failed"
            statuses = {task["id"]: task["status"] for task in state["tasks"]}
            assert statuses == {"t1": "completed", "t2": "failed", "t3": "failed"}
            assert "重启" in state["tasks"][1]["error"]
            assert state["ended_at"] > 0
            assert state["duration_ms"] is not None and state["duration_ms"] >= 0
            members = {member["name"]: member for member in state["members"]}
            assert members["执行员"]["status"] == "error"
            assert members["执行员"]["task_id"] is None
            # 已完成的历史团队不应被改写
            done = db.get(AgentTeamRun, done_id)
            assert done.status == "completed"
            assert done.state["phase"] == "completed"
    finally:
        with SessionLocal() as db:
            for team_id in (stale_id, done_id):
                row = db.get(AgentTeamRun, team_id)
                if row is not None:
                    db.delete(row)
            db.commit()


# ---------------------------------------------------------------- 依赖注入 / 快照
def test_dependency_outputs_truncate_and_survive_cycles():
    """依赖产出注入：单项截断 2000 字、总量不超过 12000 字，环依赖不会死循环。"""
    chain: dict[str, team.TeamTask] = {}
    previous = None
    for index in range(1, 9):
        task_id = f"t{index}"
        chain[task_id] = team.TeamTask(
            id=task_id,
            subject=f"任务{index}",
            assignee="甲",
            dependencies=[previous] if previous else [],
            status="completed",
            result=f"标记{index}" + "内容" * 1500,
        )
        previous = task_id
    target = team.TeamTask(id="t9", subject="汇总", assignee="乙", dependencies=["t8"])
    text = team._collect_dependency_outputs(chain, target)
    assert text
    assert len(text) <= 12001
    # 超出总量时优先保留最近的依赖产出
    assert "标记8" in text
    assert "标记1" not in text

    # 环依赖（a → b → a）也必须安全返回
    cyclic = {
        "a": team.TeamTask(
            id="a", subject="A", assignee="甲", dependencies=["b"], status="completed", result="A产出"
        ),
        "b": team.TeamTask(
            id="b", subject="B", assignee="乙", dependencies=["a"], status="completed", result="B产出"
        ),
    }
    text = team._collect_dependency_outputs(
        cyclic, team.TeamTask(id="c", subject="C", assignee="丙", dependencies=["a"])
    )
    assert "A产出" in text and "B产出" in text


def test_latest_team_state_returns_newest(client):
    """同一会话多次运行：latest 必须返回最近一次快照。"""
    from datetime import UTC, datetime, timedelta

    from app.database import SessionLocal
    from app.models import AgentTeamRun

    session_id = _create_session(client, "多次运行")
    base = datetime.now(UTC) - timedelta(minutes=5)
    older_id, newer_id = "teamolder001", "teamnewer001"
    with SessionLocal() as db:
        db.add(
            AgentTeamRun(
                id=older_id,
                session_id=session_id,
                run_id="run-old",
                goal="第一次运行",
                status="completed",
                state={"team_id": older_id, "phase": "completed", "status": "completed"},
                created_at=base,
                updated_at=base,
            )
        )
        db.add(
            AgentTeamRun(
                id=newer_id,
                session_id=session_id,
                run_id="run-new",
                goal="第二次运行",
                status="completed",
                state={"team_id": newer_id, "phase": "completed", "status": "completed"},
                created_at=base + timedelta(minutes=1),
                updated_at=base + timedelta(minutes=1),
            )
        )
        db.commit()
        try:
            state = team.latest_team_state(db, session_id)
            assert state is not None and state["team_id"] == newer_id
        finally:
            for team_id in (older_id, newer_id):
                row = db.get(AgentTeamRun, team_id)
                if row is not None:
                    db.delete(row)
            db.commit()


def test_list_team_runs_scopes_by_user():
    """团队看板按用户隔离：非 admin 只能看到自己或历史无归属会话的团队。"""
    from app.database import SessionLocal
    from app.models import AgentTeamRun, ChatSession

    suffix = uuid.uuid4().hex[:8]
    bob_session = f"bobs{suffix}"
    admin_session = f"adms{suffix}"
    free_session = f"frees{suffix}"
    with SessionLocal() as db:
        db.add(ChatSession(id=bob_session, title="Bob 的会话", user_id="bob"))
        db.add(ChatSession(id=admin_session, title="Admin 的会话", user_id="admin"))
        db.add(ChatSession(id=free_session, title="历史会话", user_id=None))
        for team_id, session_id in (
            ("teambob001", bob_session),
            ("teamadm001", admin_session),
            ("teamfree001", free_session),
        ):
            db.add(
                AgentTeamRun(
                    id=team_id,
                    session_id=session_id,
                    run_id=f"run-{team_id}",
                    goal=f"目标-{team_id}",
                    status="completed",
                    state={"team_id": team_id, "phase": "completed", "status": "completed"},
                )
            )
        db.commit()
        try:
            bob_rows = team.list_team_runs(db, username="bob", limit=50)
            bob_ids = {row["team_id"] for row in bob_rows}
            assert "teambob001" in bob_ids
            assert "teamfree001" in bob_ids
            assert "teamadm001" not in bob_ids
            bob_row = next(row for row in bob_rows if row["team_id"] == "teambob001")
            assert bob_row["session_title"] == "Bob 的会话"

            admin_ids = {row["team_id"] for row in team.list_team_runs(db, username="admin", limit=50)}
            assert {"teambob001", "teamadm001", "teamfree001"} <= admin_ids
        finally:
            for team_id in ("teambob001", "teamadm001", "teamfree001"):
                row = db.get(AgentTeamRun, team_id)
                if row is not None:
                    db.delete(row)
            for session_id in (bob_session, admin_session, free_session):
                row = db.get(ChatSession, session_id)
                if row is not None:
                    db.delete(row)
            db.commit()


def test_normalize_roles_dedup_and_limit():
    """角色规范化：空名丢弃、重名自动加序号、最多 8 条、职责回退为定位。"""
    from app.schemas import AgentTeamRoleIn

    raw = [{"name": "甲", "role": "定位", "description": ""} for _ in range(10)]
    raw += [
        "not-a-dict",
        {"name": "   "},
        {"role": "只有定位"},
        AgentTeamRoleIn(name="乙", role="角色", description="职责"),
    ]
    roles = team.normalize_roles(raw)
    assert len(roles) == 8
    assert roles[0]["name"] == "甲"
    assert roles[1]["name"] == "甲2"
    assert roles[0]["description"] == "定位"

    assert team.normalize_roles(None) == []
    assert team.normalize_roles({"name": "x"}) == []

    templated = team.config_roles(
        team.AgentTeamConfig(
            id="default",
            max_members=3,
            roles=[{"name": f"成员{i}", "role": "执行"} for i in range(1, 6)],
        )
    )
    assert [role["name"] for role in templated] == ["成员1", "成员2", "成员3"]
    # 未配置角色时回落到内置默认角色
    assert [role["name"] for role in team.config_roles(team.AgentTeamConfig(id="default", roles=[]))][
        :3
    ] == ["分析员", "执行员", "审核员"]


def test_save_team_state_swallows_errors():
    """快照持久化失败不影响对话主流程。"""

    class BrokenFactory:
        def __call__(self):
            raise RuntimeError("数据库不可用")

    state = {"team_id": "teamx", "session_id": "s", "run_id": "r"}
    team.save_team_state(None, state)
    team.save_team_state(BrokenFactory(), state)


def test_deferred_delta_events_are_all_persisted(client, monkeypatch):
    """增量事件合并提交后仍完整落库：seq 连续、无丢失，run/end 触发最后一次提交。"""
    from app.database import SessionLocal
    from app.models import TraceEvent

    async def fake_member_task(**kwargs):
        member_emit = kwargs["emit"]
        for index in range(40):
            member_emit("message/delta", {"text": f"片段{index}"})
        return "完成"

    monkeypatch.setattr(team, "_run_member_task", fake_member_task)
    _set_config(
        client, enabled=True, trigger="command", planning_mode="template", quality_gate=False
    )
    session_id = _create_session(client, "增量落库")
    events = _run(client, session_id, "/team 验证增量事件落库")
    run_id = next(event["payload"]["run_id"] for event in events if event["event_type"] == "run/start")

    with SessionLocal() as db:
        rows = db.query(TraceEvent).filter(TraceEvent.run_id == run_id).all()
        seqs = sorted(row.seq for row in rows)
        delta_rows = [
            row
            for row in rows
            if row.event_type in ("agent/delta", "message/delta", "message/reasoning/delta")
        ]

    # 三个任务各输出 40 条增量，全部落库且序号连续无缺口（另含队长汇总的增量）
    fragment_texts = [
        row.payload.get("text") for row in delta_rows if str(row.payload.get("text", "")).startswith("片段")
    ]
    assert len(fragment_texts) == 120, (len(rows), len(delta_rows), run_id)
    assert {"片段0", "片段39"} <= set(fragment_texts)
    assert seqs == list(range(1, len(seqs) + 1))


def test_member_transcript_replays_prompt_steps_and_output(client, monkeypatch):
    """成员会话回放：任务提示、增量合并、工具调用、完整产出均可取回。"""

    async def fake_member_task(**kwargs):
        task = kwargs["task"]
        member = kwargs["member"]
        emit = kwargs["emit"]
        emit(
            "agent/prompt",
            {
                "member": member.name,
                "task_id": task.id,
                "subject": task.subject,
                "prompt": f"请完成 {task.id}",
            },
        )
        emit("agent/delta", {"member": member.name, "kind": "content", "text": "第一段"})
        emit("agent/delta", {"member": member.name, "kind": "content", "text": "第二段"})
        emit(
            "agent/tool",
            {"member": member.name, "phase": "call", "tool": "shell", "arguments": {"cmd": "df -h"}},
        )
        emit(
            "agent/tool",
            {
                "member": member.name,
                "phase": "result",
                "tool": "shell",
                "content": "/dev/sda1 80%",
                "is_error": False,
            },
        )
        return f"产出-{task.id}"

    monkeypatch.setattr(team, "_run_member_task", fake_member_task)
    _set_config(
        client, enabled=True, trigger="command", planning_mode="template", quality_gate=False
    )
    session_id = _create_session(client, "成员会话回放")
    _run(client, session_id, "/team 验证成员会话回放")

    latest = client.get(f"/api/agent-teams/sessions/{session_id}/latest").json()
    team_id = latest["team"]["team_id"]
    member_name = latest["team"]["members"][0]["name"]

    resp = client.get(f"/api/agent-teams/teams/{team_id}/members/{member_name}/transcript")
    assert resp.status_code == 200
    body = resp.json()
    assert body["member"] == member_name
    assert body["prompt"].startswith("请完成")
    assert body["task_subject"]
    assert body["output"].startswith("产出-")

    kinds = [item["kind"] for item in body["items"]]
    # 相邻增量合并为一段正文，工具调用与结果各一条
    assert kinds.count("content") == 1
    assert kinds.count("tool") == 2
    content = next(item for item in body["items"] if item["kind"] == "content")
    assert content["text"] == "第一段第二段"

    missing = client.get(f"/api/agent-teams/teams/{team_id}/members/不存在/transcript")
    assert missing.status_code == 404


def test_run_team_gate_disabled_has_no_verdict(monkeypatch):
    """关闭质量门禁：回到三步编排，且不输出门禁结论。"""

    async def fake_member_task(**kwargs):
        return f"产出-{kwargs['task'].id}"

    monkeypatch.setattr(team, "_run_member_task", fake_member_task)
    outcome = asyncio.run(
        team.run_team(
            "sess",
            "run",
            [{"type": "text", "text": "目标"}],
            _context(),
            _team_config(quality_gate=False),
            lambda event_type, payload: None,
        )
    )
    assert [task["id"] for task in outcome.team_state["tasks"]] == ["t1", "t2", "t3"]
    assert all(task["stage"] == "work" for task in outcome.team_state["tasks"])
    assert outcome.team_state["verdict"] == ""
    assert outcome.team_state["gate_failures"] == []


# ---------------------------------------------------------------- 角色绑定 Preset
def test_role_preset_roundtrip_and_member_propagation(client):
    """角色复用 Agent Preset：配置回显 / 未知 Preset 拒绝 / 旧角色兼容 / 成员携带。"""
    resp = client.post(
        "/api/presets",
        json={"name": "团队角色预设", "system_prompt": "你是诊断专家。"},
    )
    assert resp.status_code == 201, resp.text
    preset_id = resp.json()["id"]

    saved = _set_config(
        client,
        roles=[
            {"name": "诊断员", "role": "故障诊断", "description": "定位根因", "preset_id": preset_id},
            {"name": "处置员", "role": "执行修复", "description": "执行变更"},
        ],
    )
    assert saved["roles"][0]["preset_id"] == preset_id
    assert saved["roles"][1]["preset_id"] is None
    again = client.get("/api/agent-teams/config").json()
    assert again["roles"][0]["preset_id"] == preset_id

    # 未知 Preset 保存被拒绝
    bad = _config_payload(
        roles=[{"name": "诊断员", "preset_id": "not-exists"}, {"name": "处置员"}]
    )
    assert client.put("/api/agent-teams/config", json=bad).status_code == 400

    # 0.1.0 旧角色（无 preset_id / model_mode）规范化保持兼容
    normalized = team.normalize_roles([{"name": "旧角色", "role": "执行"}])
    assert normalized[0]["preset_id"] is None
    assert normalized[0]["model_mode"] == "inherit"

    # 模板规划与模型规划装配成员时都携带 preset_id
    cfg = team.AgentTeamConfig(
        id="t",
        roles=[{"name": "诊断员", "role": "诊断", "preset_id": preset_id}],
        planning_mode="template",
    )
    plan = team.build_template_plan(cfg, "测试目标")
    assert plan.members[0].preset_id == preset_id

    cfg_model = team.AgentTeamConfig(
        id="t2",
        roles=[{"name": "诊断员", "role": "诊断", "preset_id": preset_id}],
        planning_mode="model",
        max_tasks=4,
    )
    members = [
        team.TeamMember(name="诊断员", role="诊断"),
    ]
    model_mode, model_config_id, member_preset = team._role_binding(cfg_model, "诊断员")
    assert member_preset == preset_id
    assert model_mode == "inherit"
    assert members  # 仅供可读性
