"""多 Agent 协作编排核心。

参考 NanmiCoder/dsh-agent-teams 的队长 + 共享任务图模型，按本项目运行时适配：
- 队长用会话模型规划，把目标拆成任务图，只有真实数据依赖才串行；
- 成员是独立运行时实例，按角色执行任务，依赖结果注入下游；
- 任务按拓扑并发调度，失败重试一次并向下游传播 skip；
- 全程通过 emit 推送 team/* 事件，并把团队快照持久化到 AgentTeamRun；
- 队长最后流式汇总，成员输出只进团队面板，不进入主气泡。

设计边界：不实现参考仓库的跨进程 durable 子会话、邮件信箱和人工审批，
保持与现有 RunManager/SSE 体系兼容。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from ..models import AgentTeamConfig, AgentTeamRun, ModelConfig, Preset
from . import model_routing
from .dsh_runtime import ContentBlock, EventCallback, ModelParams, RuntimeContext
from .local_runtime import LocalHarnessRuntime
from .model_failover import (
    Candidate,
    ErrorVerdict,
    FailoverPolicy,
    build_candidates as _build_failover_candidates,
    params_from_model_config,
    run_with_failover,
)
from .workspace_tools import workspace_display

logger = logging.getLogger(__name__)

# 内置默认角色：配置 roles 为空时使用；覆盖「分析 → 执行 → 审核」的最小闭环
DEFAULT_ROLES: list[dict[str, str]] = [
    {
        "name": "分析员",
        "role": "需求分析与任务拆解",
        "description": "梳理目标、约束与验收标准，输出清晰的任务清单与关键假设",
    },
    {
        "name": "执行员",
        "role": "方案执行",
        "description": "按任务要求调用可用工具完成核心工作，产出可复用、可验证的结果",
    },
    {
        "name": "审核员",
        "role": "质量审核",
        "description": "复核执行结果，指出风险、缺口与改进建议，并给出明确结论",
    },
]

_COMMAND_RE = re.compile(r"^\s*/(?:team|agent-teams)(?:\s+|$)", re.IGNORECASE)
_FALLBACK_GOAL = "请分析当前会话提供的信息，给出结论与可执行的下一步。"

# 「多 Agent 协作」内置插件的 key：插件启停与设置页开关共用同一状态
AGENT_TEAMS_PLUGIN_KEY = "dsh-agent-teams"

# 质量门禁阶段：验证 / 审查阶段的失败决定团队门禁结论
_GATE_STAGES = ("verification", "review")
# 阶段差异化执行要求，仅对门禁阶段追加，避免污染原有模板任务
_STAGE_GUIDANCE: dict[str, str] = {
    "verification": "必须给出 PASS 或 FAIL 的明确判定，并列出支撑判定的事实依据（命令输出、日志、指标或文件位置）。",
    "review": "输出审查结论、风险清单以及是否放行（approve / hold）的明确意见。",
    "integration": "汇总上游各阶段产出，给出可交付结论、遗留项与下一步建议。",
}


# ------------------------------------------------------------------ 数据结构
@dataclass
class TeamMember:
    """一名团队成员（子 Agent）。

    model_mode 决定该成员使用的模型：
    - inherit：继承团队模型（0.1.0 默认行为，天然兼容历史配置）；
    - explicit：使用 model_config_id 指定的独立模型；
    - route：按团队路由策略为本任务动态选择模型。
    """

    name: str
    role: str = ""
    description: str = ""
    status: str = "idle"  # idle | working | completed | error
    task_id: str | None = None
    output: str = ""
    model: str = ""
    model_mode: str = "inherit"
    model_config_id: str = ""
    model_reason: str = ""
    # 复用已有 Agent Preset：成员执行时应用该预设的提示词 / 技能 / MCP / 插件
    preset_id: str = ""
    # 本成员任务执行过程中的模型故障切换轨迹
    failover: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class TeamTask:
    """共享任务图中的一个任务。"""

    id: str
    subject: str
    assignee: str
    dependencies: list[str] = field(default_factory=list)
    # 门禁阶段：analysis | implementation | verification | review | integration；
    # work 表示未启用门禁的通用任务
    stage: str = "work"
    status: str = "pending"  # pending | in_progress | completed | failed | skipped
    result: str = ""
    error: str = ""
    duration_ms: int | None = None
    started_at: float | None = None


@dataclass
class TeamPlan:
    """规划结果。"""

    team_name: str
    members: list[TeamMember]
    tasks: list[TeamTask]
    source: str = "template"  # model | template | fast
    warning: str = ""


@dataclass
class TeamOutcome:
    """一次团队运行的最终产出。"""

    final_response: str
    reasoning: str
    finish_reason: str
    team_state: dict[str, Any]


# ------------------------------------------------------------------ 配置读取
def get_agent_team_config(db: Session) -> AgentTeamConfig:
    """读取单行配置；不存在则创建默认（关闭）配置并返回。"""
    cfg = db.get(AgentTeamConfig, "default")
    if cfg is None:
        cfg = AgentTeamConfig(id="default", roles=[])
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def agent_teams_plugin_enabled(db: Session) -> bool:
    """「多 Agent 协作」内置插件是否启用；插件记录不存在时按启用处理。"""
    from ..models import Plugin

    row = db.query(Plugin).filter(Plugin.key == AGENT_TEAMS_PLUGIN_KEY).first()
    return row is None or bool(row.enabled)


def set_agent_teams_plugin_enabled(db: Session, enabled: bool) -> None:
    """同步插件启用状态（不提交事务）；插件记录不存在时忽略。"""
    from ..models import Plugin

    row = db.query(Plugin).filter(Plugin.key == AGENT_TEAMS_PLUGIN_KEY).first()
    if row is not None:
        row.enabled = bool(enabled)


def set_agent_team_enabled(db: Session, enabled: bool) -> None:
    """同步多 Agent 协作配置的 enabled（不提交事务），供插件页开关调用。"""
    cfg = get_agent_team_config(db)
    cfg.enabled = bool(enabled)


_MODEL_MODES = ("inherit", "explicit", "route")


def _normalize_model_mode(value: Any) -> str:
    mode = str(value or "").strip().lower()
    return mode if mode in _MODEL_MODES else "inherit"


def normalize_roles(raw: Any) -> list[dict[str, Any]]:
    """把角色输入规范化为 [{name, role, description, model_mode, model_config_id, preset_id}]。

    旧版本角色只有 name/role/description，缺失的 model_mode 默认 inherit，
    model_config_id 默认空，保持 0.1.0 配置兼容；preset_id 为 0.1.1 新增，
    旧数据缺失时按未绑定 Preset 处理。
    """
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw[:8]:
        if hasattr(item, "model_dump"):
            item = item.model_dump()
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:32]
        if not name:
            continue
        base = name
        suffix = 2
        while name in seen:
            name = f"{base}{suffix}"[:32]
            suffix += 1
        seen.add(name)
        role = str(item.get("role") or "").strip()[:64]
        description = str(item.get("description") or "").strip()[:256] or role
        model_mode = _normalize_model_mode(item.get("model_mode"))
        model_config_id = str(item.get("model_config_id") or "").strip()[:32]
        preset_id = str(item.get("preset_id") or "").strip()[:32]
        result.append(
            {
                "name": name,
                "role": role,
                "description": description,
                "model_mode": model_mode,
                "model_config_id": model_config_id or None,
                "preset_id": preset_id or None,
            }
        )
    return result


def config_roles(config: AgentTeamConfig, *, limit: int | None = None) -> list[dict[str, Any]]:
    """配置角色（空则内置默认），并按团队规模裁剪。"""
    roles = normalize_roles(config.roles) or [dict(role) for role in DEFAULT_ROLES]
    cap = limit if limit is not None else max(2, int(config.max_members or 4))
    return roles[: max(1, cap)]


def quality_gate_enabled(config: AgentTeamConfig) -> bool:
    """质量门禁是否开启。

    未落库的配置对象取不到列默认值（SQLAlchemy 默认值在 INSERT 时生效），
    此时按开启处理，与表默认值保持一致。
    """
    value = getattr(config, "quality_gate", True)
    return True if value is None else bool(value)


def _role_binding(config: AgentTeamConfig, name: str) -> tuple[str, str, str]:
    """按角色名回查配置里的模型模式、模型 id 与绑定的 Preset id。"""
    for role in normalize_roles(config.roles):
        if role["name"] == name:
            return (
                str(role.get("model_mode") or "inherit"),
                str(role.get("model_config_id") or ""),
                str(role.get("preset_id") or ""),
            )
    return "inherit", "", ""


def _params_from_id(session_factory: Any, model_id: str) -> ModelParams | None:
    """按 model_configs.id 读取模型参数；不存在或读取失败返回 None。"""
    model_id = (model_id or "").strip()
    if not model_id or session_factory is None:
        return None
    try:
        with session_factory() as db:
            cfg = db.get(ModelConfig, model_id)
            if cfg is None:
                return None
            return params_from_model_config(cfg)
    except Exception:  # noqa: BLE001 - 配置读取失败不应阻断对话
        logger.exception("读取模型配置失败: %s", model_id)
        return None


def team_member_params(config: AgentTeamConfig, context: RuntimeContext) -> ModelParams:
    """团队模型：配置指定且有效时用该 ModelConfig，否则跟随会话模型。"""
    model_id = (config.member_model_config_id or "").strip()
    if not model_id:
        return context.model_params
    return _params_from_id(context.session_factory, model_id) or context.model_params


def reserve_member_params(config: AgentTeamConfig, context: RuntimeContext) -> ModelParams:
    """0.1.0 兼容入口：等价于 team_member_params。"""
    return team_member_params(config, context)


def _route_params(
    config: AgentTeamConfig,
    context: RuntimeContext,
    member: TeamMember,
    task: TeamTask,
) -> tuple[ModelParams | None, str]:
    """按团队路由策略为当前任务选模型，返回（参数, 原因）。"""
    if context.session_factory is None:
        return None, "缺少模型配置会话，无法路由"
    strategy = (getattr(config, "routing_strategy", "quality") or "quality").strip()
    task_text = "\n".join(
        part
        for part in (member.role, member.description, task.subject, task.stage, task.id)
        if part
    )
    try:
        with context.session_factory() as db:
            decision = model_routing.route(db, task_text, strategy)
            if decision.model is None:
                return None, decision.reason
            return params_from_model_config(decision.model), decision.reason
    except Exception as exc:  # noqa: BLE001 - 路由失败回退团队模型
        logger.exception("任务级模型路由失败")
        return None, f"路由失败：{exc}"


def resolve_member_params(
    config: AgentTeamConfig,
    member: TeamMember,
    task: TeamTask,
    context: RuntimeContext,
) -> tuple[ModelParams, str, str]:
    """解析单个成员本次任务使用的模型，返回（参数, 模式, 选择原因）。"""
    mode = _normalize_model_mode(member.model_mode)
    if mode == "route":
        params, reason = _route_params(config, context, member, task)
        if params is not None:
            return params, "route", reason
        return (
            team_member_params(config, context),
            "inherit",
            f"智能路由不可用（{reason}），已回退团队模型",
        )
    if mode == "explicit":
        params = _params_from_id(context.session_factory, member.model_config_id)
        if params is not None:
            label = member.model_config_id or params.model
            return params, "explicit", f"独立指定模型（{label}）"
        return (
            team_member_params(config, context),
            "inherit",
            "独立指定的模型配置不可用，已回退团队模型",
        )
    return team_member_params(config, context), "inherit", "继承团队模型"


def preview_member_model(
    db: Session, config: AgentTeamConfig, member: TeamMember, goal: str
) -> dict[str, str]:
    """编排预览用：返回成员预计使用的模型与模式（不执行、不落库）。"""
    mode = _normalize_model_mode(member.model_mode)
    if mode == "explicit" and member.model_config_id:
        cfg = db.get(ModelConfig, member.model_config_id)
        if cfg is not None:
            return {
                "model": cfg.model,
                "model_name": cfg.name,
                "model_mode": "explicit",
                "model_reason": f"独立指定模型（{cfg.name}）",
            }
    elif mode == "route":
        strategy = (getattr(config, "routing_strategy", "quality") or "quality").strip()
        decision = model_routing.route(
            db, f"{member.role}\n{member.description}\n{goal}", strategy
        )
        if decision.model is not None:
            return {
                "model": decision.model.model,
                "model_name": decision.model.name,
                "model_mode": "route",
                "model_reason": decision.reason,
            }
    cfg = (
        db.get(ModelConfig, config.member_model_config_id)
        if (config.member_model_config_id or "").strip()
        else None
    )
    if cfg is not None:
        return {
            "model": cfg.model,
            "model_name": cfg.name,
            "model_mode": "inherit",
            "model_reason": f"继承团队模型（{cfg.name}）",
        }
    return {
        "model": "",
        "model_name": "",
        "model_mode": "inherit",
        "model_reason": "继承团队模型（跟随会话模型）",
    }


def failover_policy(config: AgentTeamConfig) -> FailoverPolicy:
    """读取团队模型故障切换策略（旧配置默认关闭）。"""
    return FailoverPolicy.from_config(config)


def failover_candidates(
    db: Session,
    config: AgentTeamConfig,
    primary: ModelParams,
    *,
    primary_label: str = "主模型",
) -> list[Candidate]:
    """主模型 + 备用模型候选列表；未启用切换时只返回主模型。"""
    return _build_failover_candidates(
        db,
        failover_policy(config),
        primary,
        primary_label=primary_label,
    )


def _member_failover_classifier(exc: BaseException) -> ErrorVerdict:
    """成员任务超时来自任务级 wait_for，重试同一慢模型无意义，直接切换备用。"""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return ErrorVerdict(False, "timeout", "任务执行超时，切换备用模型")
    from .model_failover import classify_error

    return classify_error(exc)


def should_activate_team(
    config: AgentTeamConfig, text: str, *, forced: bool = False
) -> tuple[bool, str]:
    """判断本次消息是否进入多 Agent 协作，并返回去掉命令前缀后的目标。

    forced=True 表示前端「团队协作」开关显式开启：无需 /team 前缀即可触发，
    若文本里仍带命令前缀则自动剥离；全局未开启协作时仍然不触发。
    """
    raw = text or ""
    if not config.enabled:
        return False, raw
    if forced:
        match = _COMMAND_RE.match(raw)
        goal = raw[match.end() :].strip() if match is not None else raw.strip()
        return True, goal or _FALLBACK_GOAL
    if config.trigger == "always":
        return True, (raw.strip() or _FALLBACK_GOAL)
    match = _COMMAND_RE.match(raw)
    if match is not None:
        goal = raw[match.end() :].strip() or _FALLBACK_GOAL
        return True, goal
    return False, raw


# ------------------------------------------------------------------ 规划
def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else f"{text[:limit]}…"


# 成员产出的保留长度：面板详情需要展示较完整的产出，同时避免快照写入过大
MEMBER_OUTPUT_LIMIT = 12000


def build_template_plan(config: AgentTeamConfig, goal: str, *, fast: bool = False) -> TeamPlan:
    """模板规划：按配置角色生成任务图，无数据依赖的任务并行执行。

    质量门禁开启（且非 fast）时，3 人及以上团队按
    「需求分析 → 实现 → 验证 → 审查 → 集成」编排五阶段主链，
    其中需求分析（t1）与实现（t2）互不依赖、并行推进，验证同时等待两者产出；
    验证与审查共用第 3 名成员；2 人团队简化为「分析 ∥ 实现 → 验证」。
    关闭门禁或 fast=True 时回退原有「分析 → 执行（→ 审核）」编排，
    fast 只保留「分析 → 执行」两步，用于压缩模型调用轮次。
    """
    roles = config_roles(config)
    members = [
        TeamMember(
            name=role["name"],
            role=role.get("role") or "",
            description=role.get("description") or "",
            model_mode=str(role.get("model_mode") or "inherit"),
            model_config_id=str(role.get("model_config_id") or ""),
            preset_id=str(role.get("preset_id") or ""),
        )
        for role in roles
    ]
    goal_short = _clip(goal, 120)
    tasks: list[TeamTask] = []
    gate = quality_gate_enabled(config) and not fast

    def add(
        task_id: str,
        subject: str,
        assignee: str,
        deps: list[str] | None = None,
        stage: str = "work",
    ) -> None:
        tasks.append(
            TeamTask(
                id=task_id,
                subject=_clip(subject, 200),
                assignee=assignee,
                dependencies=list(deps or []),
                stage=stage,
            )
        )

    if len(members) == 1:
        add("t1", f"完成目标：{goal_short}", members[0].name)
    elif gate:
        # 主链固定为 t1..t5；成员数不足 3 时省去审查与集成阶段
        add(
            "t1",
            f"分析需求与验收标准：{goal_short}",
            members[0].name,
            stage="analysis",
        )
        add(
            "t2",
            f"实现目标：{goal_short}",
            members[1].name,
            stage="implementation",
        )
        add(
            "t3",
            "验证实现结果，给出 PASS/FAIL 判定与证据",
            members[2].name if len(members) >= 3 else members[1].name,
            ["t1", "t2"],
            stage="verification",
        )
        if len(members) >= 3:
            add(
                "t4",
                "质量审查：输出结论、风险与是否放行",
                members[2].name,
                ["t3"],
                stage="review",
            )
            add(
                "t5",
                "集成汇总上游产出，给出可交付结论",
                members[1].name,
                ["t4"],
                stage="integration",
            )
            # 额外成员复核实现结果，挂在主链之外，不打乱 t1..t5 的顺序
            for idx, member in enumerate(members[3:], start=6):
                add(
                    f"t{idx}",
                    f"{member.role or member.name}：复核实现结果",
                    member.name,
                    ["t2"],
                )
    else:
        add("t1", f"分析目标与约束：{goal_short}", members[0].name)
        # t1/t2 相互独立：分析与执行并行推进，审核等待两者产出
        add("t2", f"执行目标：{goal_short}", members[1].name)
        if not fast and len(members) >= 3:
            add("t3", "审核执行结果，指出风险与改进建议", members[2].name, ["t1", "t2"])
        if not fast:
            for idx, member in enumerate(members[3:], start=4):
                add(f"t{idx}", f"{member.role or member.name}：复核执行结果", member.name, ["t2"])

    # 任务上限：保留最靠前的任务，保证核心链路优先
    limit = 2 if fast else max(1, int(config.max_tasks or 8))
    tasks = tasks[:limit]
    return TeamPlan(
        team_name="快速协作团队" if fast else "协作团队",
        members=members,
        tasks=tasks,
        source="fast" if fast else "template",
    )


def _extract_json(text: str) -> dict[str, Any]:
    """从模型输出中提取 JSON 对象（兼容 ```json 围栏与前后说明文字）。"""
    raw = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
    if fenced:
        raw = fenced.group(1)
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        raw = raw[start : end + 1]
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("规划结果不是 JSON 对象")
    return data


def parse_model_plan(text: str, config: AgentTeamConfig) -> TeamPlan:
    """解析并校验模型规划，自动修复重复 id、未知依赖/负责人与依赖环。"""
    data = _extract_json(text)
    team_name = _clip(str(data.get("team_name") or "协作团队"), 64) or "协作团队"

    raw_members = data.get("members")
    if not isinstance(raw_members, list):
        raise ValueError("规划缺少 members 数组")
    members: list[TeamMember] = []
    seen_names: set[str] = set()
    for item in raw_members[: max(2, int(config.max_members or 4))]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:32]
        if not name or name in seen_names:
            continue
        seen_names.add(name)
        role = str(item.get("role") or item.get("focus") or "").strip()[:64]
        description = (
            str(item.get("focus") or item.get("description") or role).strip()[:256]
        )
        model_mode, model_config_id, preset_id = _role_binding(config, name)
        members.append(
            TeamMember(
                name=name,
                role=role,
                description=description,
                model_mode=model_mode,
                model_config_id=model_config_id,
                preset_id=preset_id,
            )
        )
    if not members:
        raise ValueError("规划至少需要 1 名成员")

    raw_tasks = data.get("tasks")
    if not isinstance(raw_tasks, list):
        raise ValueError("规划缺少 tasks 数组")
    tasks: list[TeamTask] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_tasks[: max(1, int(config.max_tasks or 8))]):
        if not isinstance(item, dict):
            continue
        task_id = str(item.get("id") or "").strip()
        if not task_id:
            task_id = f"t{idx + 1}"
        base = task_id
        suffix = 2
        while task_id in seen_ids:
            task_id = f"{base}_{suffix}"
            suffix += 1
        seen_ids.add(task_id)
        subject = _clip(str(item.get("subject") or ""), 200)
        if not subject:
            subject = "完成团队目标"
        assignee = str(item.get("assignee") or "").strip()
        if assignee not in seen_names:
            assignee = members[0].name
        deps_raw = item.get("dependencies")
        deps = []
        if isinstance(deps_raw, list):
            for dep in deps_raw:
                dep = str(dep).strip()
                if dep and dep != task_id and dep not in deps:
                    deps.append(dep)
        tasks.append(TeamTask(id=task_id, subject=subject, assignee=assignee, dependencies=deps))
    if not tasks:
        raise ValueError("规划至少需要 1 个任务")

    # 只保留指向实际存在任务的依赖
    ids = {task.id for task in tasks}
    for task in tasks:
        task.dependencies = [dep for dep in task.dependencies if dep in ids]

    # 环检测：Kahn 拓扑排序后仍未出队的节点处于环中，清空其依赖即可解开
    indegree = {task.id: 0 for task in tasks}
    dependents: dict[str, list[str]] = {task.id: [] for task in tasks}
    for task in tasks:
        for dep in task.dependencies:
            indegree[task.id] += 1
            dependents[dep].append(task.id)
    queue = [task_id for task_id, deg in indegree.items() if deg == 0]
    visited: set[str] = set()
    while queue:
        current = queue.pop(0)
        visited.add(current)
        for nxt in dependents[current]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    for task in tasks:
        if task.id not in visited:
            task.dependencies = []

    return TeamPlan(team_name=team_name, members=members, tasks=tasks, source="model")


async def _call_plan_model(goal: str, config: AgentTeamConfig, params: ModelParams) -> str:
    """调用 OpenAI 兼容端点生成规划 JSON。"""
    import httpx

    roles = config_roles(config)
    system_prompt = (
        "你是多 Agent 团队的队长，负责把用户目标拆解成可执行、有依赖的任务图。\n"
        "只输出严格 JSON，不要输出解释、Markdown 以外的任何文字。\n"
        'JSON 结构：{"team_name": "...", "members": [{"name": "...", "role": "...", '
        '"focus": "..."}], "tasks": [{"id": "t1", "subject": "...", '
        '"assignee": "...", "dependencies": ["t0"]}]}\n'
        f"约束：成员不超过 {config.max_members} 名，任务不超过 {config.max_tasks} 个；"
        "assignee 必须是 members 中的 name；dependencies 只能引用已存在的任务 id，"
        "且不能成环；首个任务依赖为空。\n"
        "规划要尽量并行：互相独立的任务不要互相依赖，只有确实需要上游产出时才声明依赖；"
        "可并行的工作应分配给不同成员同时开始（例如分析、实现、资料收集可以并行，"
        "验证/审查再依赖这些产出）。\n"
        f"可参考的团队角色：{json.dumps(roles, ensure_ascii=False)}"
    )
    url = f"{(params.base_url or '').rstrip('/')}/chat/completions"
    payload = {
        "model": params.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"团队目标：{goal}"},
        ],
        "temperature": 0.2,
        "max_tokens": 1200,
        "stream": False,
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
        resp = await client.post(
            url, headers={"Authorization": f"Bearer {params.api_key}"}, json=payload
        )
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
    body = resp.json()
    content = ((body.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if not content.strip():
        raise ValueError("模型未返回规划内容")
    return str(content)


async def plan_team(
    goal: str, config: AgentTeamConfig, params: ModelParams
) -> tuple[TeamPlan, str]:
    """按配置规划团队；模型规划失败自动回退模板，绝不阻断对话。

    快速模式（planning_mode=fast）完全不调用规划模型，直接产出两步模板计划，
    用更粗的拆解换取更短的首次响应时间。
    """
    if config.planning_mode == "fast":
        return build_template_plan(config, goal, fast=True), ""
    if config.planning_mode == "template":
        return build_template_plan(config, goal), ""
    if not (params.base_url and params.api_key):
        plan = build_template_plan(config, goal)
        plan.warning = "未配置模型端点，已使用模板规划"
        return plan, plan.warning
    try:
        content = await _call_plan_model(goal, config, params)
        return parse_model_plan(content, config), ""
    except Exception as exc:  # noqa: BLE001 - 规划失败必须回退模板
        warning = f"模型规划失败，已回退模板：{_clip(str(exc), 200)}"
        logger.warning("多 Agent 模型规划失败: %s", exc)
        plan = build_template_plan(config, goal)
        plan.warning = warning
        return plan, warning


# ------------------------------------------------------------------ 状态快照
def _member_dict(member: TeamMember) -> dict[str, Any]:
    return {
        "name": member.name,
        "role": member.role,
        "description": member.description,
        "status": member.status,
        "task_id": member.task_id,
        "output": _clip(member.output, MEMBER_OUTPUT_LIMIT),
        "model": member.model,
        "model_mode": member.model_mode,
        "model_config_id": member.model_config_id,
        "model_reason": member.model_reason,
        "preset_id": member.preset_id,
        "failover": list(member.failover),
    }


def _task_dict(task: TeamTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "subject": task.subject,
        "assignee": task.assignee,
        "dependencies": list(task.dependencies),
        "stage": task.stage,
        "status": task.status,
        "result_preview": _clip(task.result, 1500),
        "error": _clip(task.error, 300),
        "duration_ms": task.duration_ms,
    }


def build_team_state(
    team_id: str,
    run_id: str,
    session_id: str,
    goal: str,
    phase: str,
    members: list[TeamMember],
    tasks: list[TeamTask],
    started_at: int,
    *,
    team_name: str = "协作团队",
    plan_source: str = "template",
    plan_warning: str = "",
    ended_at: int | None = None,
    duration_ms: int | None = None,
    verdict: str = "",
    gate_failures: list[str] | None = None,
    captain_model: str = "",
    routing_strategy: str = "",
    failover_enabled: bool = False,
) -> dict[str, Any]:
    """构造前端/持久化共用的团队快照。"""
    if phase in ("planning", "executing", "synthesizing"):
        status = "running"
    elif phase == "completed":
        status = "completed"
    else:
        status = "failed"
    # 汇总成员级的故障切换轨迹，执行详情可直接渲染时间线
    failover_trace: list[dict[str, Any]] = []
    for member in members:
        for entry in member.failover:
            failover_trace.append({**entry, "member": member.name})
    return {
        "team_id": team_id,
        "run_id": run_id,
        "session_id": session_id,
        "team_name": team_name,
        "goal": goal,
        "status": status,
        "phase": phase,
        "plan_source": plan_source,
        "plan_warning": plan_warning,
        # 质量门禁结论：pass / fail / 空（未启用或未产生门禁任务）
        "verdict": verdict,
        "gate_failures": list(gate_failures or []),
        # 队长汇总使用的模型、路由策略与故障切换开关（0.1.1 执行详情展示）
        "captain_model": captain_model,
        "routing_strategy": routing_strategy,
        "failover_enabled": bool(failover_enabled),
        "failover_trace": failover_trace,
        "members": [_member_dict(m) for m in members],
        "tasks": [_task_dict(t) for t in tasks],
        "started_at": started_at,
        "ended_at": ended_at,
        "duration_ms": duration_ms,
    }


def save_team_state(session_factory: Any, state: dict[str, Any]) -> None:
    """按 team_id upsert 团队快照；持久化失败不影响主流程。"""
    if session_factory is None:
        return
    try:
        with session_factory() as db:
            row = db.get(AgentTeamRun, state["team_id"])
            if row is None:
                row = AgentTeamRun(
                    id=state["team_id"],
                    session_id=state["session_id"],
                    run_id=state["run_id"],
                    goal=state.get("goal") or "",
                    status=state.get("status") or "running",
                    state=state,
                )
                db.add(row)
            else:
                row.goal = state.get("goal") or row.goal
                row.status = state.get("status") or row.status
                row.state = state
                row.updated_at = datetime.now(UTC)
            db.commit()
    except Exception:  # 面板数据不应影响对话
        logger.exception("保存多 Agent 团队快照失败")


def reconcile_interrupted_runs() -> int:
    """启动时收尾上次进程遗留的团队运行。

    进程重启后不可能还有真正执行中的团队；若不收尾，看板会一直停留在
    「某任务执行中、下游却已失败」的矛盾状态。
    """
    from ..database import SessionLocal

    fixed = 0
    try:
        with SessionLocal() as db:
            rows = db.query(AgentTeamRun).filter(AgentTeamRun.status == "running").all()
            for row in rows:
                state = dict(row.state or {})
                state["phase"] = "failed"
                state["status"] = "failed"
                # 用最后一次快照时间作为结束时间：SQLite 取回的时间是 naive，
                # 需补上 UTC 时区再换算，避免时区偏差算出负耗时。
                ended = row.updated_at or datetime.now(UTC)
                if ended.tzinfo is None:
                    ended = ended.replace(tzinfo=UTC)
                ended_ms = int(ended.timestamp() * 1000)
                state["ended_at"] = ended_ms
                started_at = state.get("started_at")
                if isinstance(started_at, (int, float)) and started_at > 0:
                    state["duration_ms"] = max(0, ended_ms - int(started_at))
                for task in state.get("tasks") or []:
                    if task.get("status") in ("pending", "in_progress"):
                        task["status"] = "failed"
                        task["error"] = "服务重启，任务已中断"
                for member in state.get("members") or []:
                    if member.get("status") == "working":
                        member["status"] = "error"
                        member["task_id"] = None
                row.state = state
                row.status = "failed"
                row.updated_at = datetime.now(UTC)
                fixed += 1
            if fixed:
                db.commit()
    except Exception:  # noqa: BLE001 - 启动清理失败不应阻断服务
        logger.exception("收尾中断的多 Agent 运行失败")
        return 0
    if fixed:
        logger.warning("已收尾 %s 个因重启中断的多 Agent 运行", fixed)
    return fixed


# ------------------------------------------------------------------ 任务执行
def _collect_dependency_outputs(
    tasks_by_id: dict[str, TeamTask], task: TeamTask, limit_total: int = 12000
) -> str:
    """递归收集已完成祖先任务的输出，供下游成员使用（单项 2000 字、总量 12000 字）。"""
    ordered: list[TeamTask] = []
    visited: set[str] = set()
    visiting: set[str] = set()

    def walk(task_id: str) -> None:
        if task_id in visited or task_id in visiting:
            return
        dep = tasks_by_id.get(task_id)
        if dep is None:
            return
        visiting.add(task_id)
        for ancestor in dep.dependencies:
            walk(ancestor)
        visiting.discard(task_id)
        visited.add(task_id)
        if dep.status == "completed" and dep.result:
            ordered.append(dep)

    for dependency in task.dependencies:
        walk(dependency)
    if not ordered:
        return ""
    formatted = [
        f"- {item.id} {item.subject}:\n  {_clip(item.result, 2000)}" for item in ordered
    ]
    selected = formatted
    while len(selected) > 1 and len("\n".join(selected)) > limit_total:
        selected = selected[1:]
    body = "\n".join(selected)
    if len(body) > limit_total:
        body = f"{body[:limit_total]}…"
    return body


def _member_prompt(
    goal: str, member: TeamMember, task: TeamTask, dependency_outputs: str
) -> str:
    # 门禁阶段追加差异化要求，确保验证/审查产出可判定的结论
    guidance = _STAGE_GUIDANCE.get(task.stage)
    stage_line = f"5. 阶段要求（{task.stage}）：{guidance}\n" if guidance else ""
    return (
        f"你是多 Agent 团队中的成员「{member.name}」，角色：{member.role or '执行成员'}。\n"
        f"团队目标：{goal}\n\n"
        f"你的任务（{task.id}）：{task.subject}\n\n"
        f"已完成依赖任务的结果：\n{dependency_outputs or '（无）'}\n\n"
        "执行要求：\n"
        "1. 只完成上面这一个任务，不要执行其他成员的任务。\n"
        "2. 直接产出可交付结果；需要查询或操作时使用可用工具。\n"
        "3. 除非缺少完成任务必需的关键参数，否则不要向用户提问。\n"
        "4. 结果用 Markdown 组织，结论先行，便于队长汇总。\n"
        f"{stage_line}"
    )


# 成员流式文本合并阈值：模型逐 token 推送，一次任务动辄上万条增量事件，
# 逐条转发/落库会造成明显写放大与前端重排开销，这里按字符数合并后再推送。
_MEMBER_DELTA_FLUSH_CHARS = 48


def _member_preset_overrides(context: RuntimeContext, member: TeamMember) -> dict[str, Any]:
    """角色绑定了 Agent Preset 时，按该预设装配成员的提示词与工具范围。

    复用 runtime_context 的装配规则：预设系统提示词 + 绑定技能 + MCP 白名单
    + 插件指令/声明式工具 + 内置工具范围 + 知识库绑定。预设不存在或读取失败
    时返回空 dict，成员回退会话上下文，不阻断协作流程。
    """
    preset_id = (member.preset_id or "").strip()
    if not preset_id or context.session_factory is None:
        return {}
    # 局部导入避免顶层循环依赖：mcp_registry/plugins/skills 均为叶子模块
    from .mcp_registry import allowed_mcp_servers, load_patches_for_preset
    from .plugins import (
        allowed_plugins,
        assemble_builtin_tool_specs,
        build_prompt_fragment,
        build_tool_specs,
    )
    from .skills import bound_skills, build_skill_fragment

    try:
        with context.session_factory() as db:
            preset = db.get(Preset, preset_id)
            if preset is None:
                return {}
            allowed_plugin_list = allowed_plugins(db, preset)
            system_prompt = preset.system_prompt or ""
            skill_fragment = build_skill_fragment(bound_skills(db, preset))
            if skill_fragment:
                system_prompt = f"{system_prompt.rstrip()}{skill_fragment}".strip()
            if preset.kb_dataset_id:
                scope_name = preset.kb_dataset_name or preset.kb_dataset_id
                system_prompt = (
                    f"{system_prompt}\n\n【知识库范围】当前预设仅绑定知识库「{scope_name}」，"
                    "kb_search 只能在该知识库内检索。"
                ).strip()
            return {
                "system_prompt": system_prompt,
                "patches": load_patches_for_preset(db, preset),
                "mcp_server_names": tuple(s.name for s in allowed_mcp_servers(db, preset)),
                "plugin_prompt": build_prompt_fragment(allowed_plugin_list),
                "plugin_tools": build_tool_specs(allowed_plugin_list),
                "builtin_tool_specs": assemble_builtin_tool_specs(db, preset),
                "kb_dataset_id": preset.kb_dataset_id,
                "kb_dataset_name": preset.kb_dataset_name,
                "citation_enabled": preset.citation_enabled,
            }
    except Exception:  # noqa: BLE001 - Preset 装配失败不应阻断团队执行
        logger.exception("应用成员 Preset 失败: %s", preset_id)
        return {}


@dataclass
class _ToolGuard:
    """副作用守卫：记录本轮是否已发起工具调用，避免故障切换时重复执行。"""

    called: bool = False


def _wrap_member_emit(
    member: TeamMember, emit: EventCallback, guard: _ToolGuard | None = None
) -> EventCallback:
    """成员事件适配：流式文本与工具事件打上成员标记，避免污染主气泡。"""

    pending = {"content": "", "reasoning": ""}

    def flush(kind: str | None = None) -> None:
        for name in [kind] if kind else list(pending):
            text = pending[name]
            if text:
                pending[name] = ""
                emit("agent/delta", {"member": member.name, "kind": name, "text": text})

    def wrapped(event_type: str, payload: dict[str, Any]) -> None:
        if event_type in ("message/delta", "message/reasoning/delta"):
            kind = "reasoning" if "reasoning" in event_type else "content"
            text = str(payload.get("text") or "")
            if text:
                pending[kind] += text
                if len(pending[kind]) >= _MEMBER_DELTA_FLUSH_CHARS:
                    flush(kind)
            return
        # 任何非增量事件前先刷新，保证文本与工具调用的先后顺序
        flush()
        if event_type == "tool/call":
            if guard is not None:
                guard.called = True
            emit("agent/tool", {"member": member.name, "phase": "call", **payload})
            return
        if event_type == "tool/result":
            emit("agent/tool", {"member": member.name, "phase": "result", **payload})
            return
        if event_type == "message/reset":
            emit("agent/reset", {"member": member.name})
            return
        if event_type == "error":
            emit("agent/error", {"member": member.name, **payload})
            return
        # user/ask 必须保持原事件名，前端据此弹窗；其余事件补充 member 后透传
        emit(event_type, {"member": member.name, **payload})

    wrapped.flush = flush
    return wrapped


async def _run_member_task(
    *,
    member: TeamMember,
    task: TeamTask,
    goal: str,
    tasks_by_id: dict[str, TeamTask],
    context: RuntimeContext,
    member_params: ModelParams,
    session_id: str,
    emit: EventCallback,
    blocks: list[ContentBlock] | None = None,
    guard: _ToolGuard | None = None,
) -> str:
    """执行单个成员任务，返回成员最终文本。"""
    # 角色绑定 Preset 时按预设装配提示词与工具范围；未绑定时沿用会话上下文
    preset_overrides = _member_preset_overrides(context, member)
    base_prompt = preset_overrides.pop("system_prompt", None)
    if base_prompt is None:
        base_prompt = context.system_prompt or "你是一个专业的智能助手。"
    member_context = replace(
        context,
        model_params=member_params,
        # 成员与主会话共用工作区，成员产出的文件对队长和用户可见
        workspace_dir=workspace_display(session_id, context.workspace_dir),
        **preset_overrides,
        system_prompt=(
            base_prompt
            + f"\n\n【团队协作角色】你是多 Agent 团队中的成员「{member.name}」，"
            f"职责：{member.role or '执行成员'}。队长负责最终汇总；"
            "你只需完成分配给你的任务，并直接输出结果。"
        ),
    )
    prompt = _member_prompt(goal, member, task, _collect_dependency_outputs(tasks_by_id, task))
    # 记录任务提示，供「成员会话」回放页展示队长分配的任务与上下文
    emit(
        "agent/prompt",
        {
            "member": member.name,
            "task_id": task.id,
            "subject": task.subject,
            "prompt": prompt,
        },
    )
    # 用户附带的图片同步给成员，避免团队模式丢失视觉信息
    images = [
        block
        for block in (blocks or [])
        if isinstance(block, dict) and block.get("type") == "image"
    ]
    runtime = LocalHarnessRuntime(member_context)
    member_emit = _wrap_member_emit(member, emit, guard)
    try:
        result = await runtime.run(
            f"{session_id}:team:{member.name}",
            [{"type": "text", "text": prompt}, *images],
            on_event=member_emit,
        )
    finally:
        # 收尾时把尚未达到阈值的尾段文本刷出去，避免丢字
        member_emit.flush()
        await runtime.close()
    if result.finish_reason == "error":
        raise RuntimeError(f"成员执行失败：{_clip(result.final_response, 200)}")
    if not result.final_response.strip():
        raise RuntimeError("成员未产出结果")
    return result.final_response


async def _execute_tasks(
    *,
    plan: TeamPlan,
    goal: str,
    context: RuntimeContext,
    config: AgentTeamConfig,
    session_id: str,
    emit: EventCallback,
    snapshot: Any,
    blocks: list[ContentBlock] | None = None,
) -> None:
    """按依赖拓扑并发执行任务。

    每个任务在启动时解析所属成员的模型（继承 / 独立 / 智能路由），
    失败按故障切换策略重试或切换备用模型；失败依赖向下游传播 skip。
    """
    members_by_name = {member.name: member for member in plan.members}
    tasks_by_id = {task.id: task for task in plan.tasks}
    done_events = {task.id: asyncio.Event() for task in plan.tasks}
    semaphore = asyncio.Semaphore(max(1, int(config.max_parallel or 1)))
    timeout_s = max(1, int(config.task_timeout_s or 300))
    policy = failover_policy(config)
    # 显式配置了更短的故障切换超时时以其为准，避免慢模型一直占用并发名额
    attempt_timeout = float(policy.timeout_s or timeout_s)

    async def _run_task(task: TeamTask) -> None:
        try:
            for dep in task.dependencies:
                event = done_events.get(dep)
                if event is not None:
                    await event.wait()
            failed_deps = [
                dep
                for dep in task.dependencies
                if tasks_by_id.get(dep) is not None
                and tasks_by_id[dep].status in ("failed", "skipped")
            ]
            if failed_deps:
                task.status = "skipped"
                task.error = f"依赖任务失败: {', '.join(failed_deps)}"
                emit(
                    "task/update",
                    {
                        "task_id": task.id,
                        "status": task.status,
                        "assignee": task.assignee,
                        "error": task.error,
                    },
                )
                snapshot()
                return

            member = members_by_name.get(task.assignee) or plan.members[0]
            # 任务级模型解析：同一团队内不同成员可以使用不同 Provider / 模型
            member_params, model_mode, model_reason = resolve_member_params(
                config, member, task, context
            )
            member.model = member_params.model
            member.model_mode = model_mode
            member.model_reason = model_reason
            async with semaphore:
                task.status = "in_progress"
                task.started_at = time.perf_counter()
                member.status = "working"
                member.task_id = task.id
                emit(
                    "task/update",
                    {"task_id": task.id, "status": task.status, "assignee": member.name},
                )
                emit(
                    "agent/status",
                    {"member": member.name, "status": "working", "task_id": task.id},
                )
                emit(
                    "agent/model",
                    {
                        "member": member.name,
                        "task_id": task.id,
                        "model": member_params.model,
                        "provider": member_params.provider,
                        "model_mode": model_mode,
                        "reason": model_reason,
                    },
                )
                snapshot()

                guard = _ToolGuard()
                candidates: list[Candidate] = [
                    Candidate(params=member_params, label=member.model or "主模型", role="primary")
                ]
                if policy.enabled and context.session_factory is not None:
                    try:
                        with context.session_factory() as mdb:
                            candidates = failover_candidates(
                                mdb, config, member_params, primary_label=member.model or "主模型"
                            )
                    except Exception:  # noqa: BLE001 - 备用模型读取失败不影响主流程
                        logger.exception("读取备用模型配置失败，仅使用主模型")

                async def _attempt(cand: Candidate) -> str:
                    return await _run_member_task(
                        member=member,
                        task=task,
                        goal=goal,
                        tasks_by_id=tasks_by_id,
                        context=context,
                        member_params=cand.params,
                        session_id=session_id,
                        emit=emit,
                        blocks=blocks,
                        guard=guard,
                    )

                last_exc: Exception | None = None
                result_text = ""
                try:
                    result_text, used_cand, trace = await run_with_failover(
                        _attempt,
                        candidates,
                        policy,
                        on_event=lambda event, payload: emit(
                            event, {"member": member.name, "task_id": task.id, **payload}
                        ),
                        guard=lambda: guard.called,
                        classify=_member_failover_classifier,
                        attempt_timeout=attempt_timeout,
                    )
                    if trace:
                        member.failover.extend(trace)
                        member.model = used_cand.params.model
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001 - 成员失败必须显性记录
                    last_exc = exc

                elapsed = int((time.perf_counter() - (task.started_at or time.perf_counter())) * 1000)
                task.duration_ms = elapsed
                if last_exc is not None:
                    task.status = "failed"
                    if isinstance(last_exc, (asyncio.TimeoutError, TimeoutError)):
                        task.error = f"任务执行超时（{int(attempt_timeout)} 秒）"
                    else:
                        task.error = _clip(str(last_exc) or type(last_exc).__name__, 300)
                    member.status = "error"
                    member.output = task.error
                    emit(
                        "task/update",
                        {
                            "task_id": task.id,
                            "status": task.status,
                            "assignee": member.name,
                            "error": task.error,
                            "duration_ms": elapsed,
                        },
                    )
                else:
                    task.status = "completed"
                    task.result = result_text
                    member.status = "completed"
                    member.output = _clip(result_text, MEMBER_OUTPUT_LIMIT)
                    emit(
                        "task/update",
                        {
                            "task_id": task.id,
                            "status": task.status,
                            "assignee": member.name,
                            "result_preview": _clip(result_text, 1500),
                            "duration_ms": elapsed,
                        },
                    )
                emit(
                    "agent/status",
                    {"member": member.name, "status": member.status, "task_id": None},
                )
                snapshot()
        except asyncio.CancelledError:
            raise

    async def run_task(task: TeamTask) -> None:
        """任务护栏：单个任务的意外异常只标记自己失败，不中断兄弟任务与整轮运行。"""
        try:
            await _run_task(task)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 基础设施异常（事件落库 / 快照）兜底
            logger.exception("任务 %s 执行异常，已标记该任务失败", task.id)
            if task.status not in ("completed", "failed", "skipped"):
                task.status = "failed"
                task.error = _clip(f"执行异常: {exc}", 300)
                member = members_by_name.get(task.assignee)
                if member is not None:
                    member.status = "error"
                    member.output = task.error
                try:
                    emit(
                        "task/update",
                        {
                            "task_id": task.id,
                            "status": task.status,
                            "assignee": task.assignee,
                            "error": task.error,
                        },
                    )
                    emit(
                        "agent/status",
                        {"member": task.assignee, "status": "error", "task_id": None},
                    )
                    snapshot()
                except Exception:  # noqa: BLE001 - 状态同步失败不应再次冒泡
                    logger.warning("任务 %s 异常状态同步失败", task.id)
        finally:
            done_events[task.id].set()

    await asyncio.gather(*(run_task(task) for task in plan.tasks))


# ------------------------------------------------------------------ 汇总
def _gate_result(tasks: list[TeamTask], quality_gate: bool) -> tuple[list[str], str]:
    """计算质量门禁结论。

    验证 / 审查阶段失败即门禁未通过；门禁开启且存在门禁阶段任务则通过；
    其余情况（未启用门禁或没有门禁任务）结论为空。
    """
    gate_failures = [
        task.id for task in tasks if task.stage in _GATE_STAGES and task.status == "failed"
    ]
    has_gate_task = any(task.stage in _GATE_STAGES for task in tasks)
    if gate_failures:
        verdict = "fail"
    elif has_gate_task and quality_gate:
        verdict = "pass"
    else:
        verdict = ""
    return gate_failures, verdict


def _synthesis_prompt(
    goal: str, tasks: list[TeamTask], verdict: str = "", gate_failures: list[str] | None = None
) -> str:
    parts: list[str] = []
    total = 0
    for task in tasks:
        body = task.result if task.status == "completed" else (task.error or "（未产出结果）")
        section = (
            f"## 任务 {task.id} · {task.subject}\n"
            f"- 负责人：{task.assignee}\n"
            f"- 状态：{task.status}\n"
            f"- 产出：{_clip(body, 2000)}\n"
        )
        if total + len(section) > 16000:
            break
        parts.append(section)
        total += len(section)

    # 门禁开启时把验证/审查结论单列，并要求最终回答显式给出门禁结论
    gate_block = ""
    if verdict:
        gate_text = "通过" if verdict == "pass" else "未通过"
        details = [
            f"- {task.id}（{task.stage}）状态 {task.status}："
            f"{_clip(task.result if task.status == 'completed' else (task.error or '未产出结果'), 600)}"
            for task in tasks
            if task.stage in _GATE_STAGES
        ]
        gate_failures = gate_failures or []
        gate_block = (
            f"质量门禁结论：{gate_text}\n"
            + (("验证/审查明细：\n" + "\n".join(details) + "\n") if details else "")
            + (
                "未通过的验证/审查任务：" + "、".join(gate_failures) + "\n"
                if gate_failures
                else ""
            )
            + "\n"
        )

    requirements = (
        "要求：\n"
        "1. 结论先行，直接回答用户目标；不要罗列内部调度过程。\n"
        "2. 综合成员成果，指出关键证据、风险与未完成项。\n"
        "3. 使用 Markdown（小标题 + 列表；涉及对比/状态/指标时使用表格）。\n"
        "4. 末尾给出可执行的下一步。\n"
    )
    if verdict:
        requirements += "5. 结合验证/审查结论，在回答末尾单独一行写明「门禁：通过」或「门禁：未通过」。\n"

    return (
        "你是多 Agent 团队的队长。成员已完成以下任务，请汇总成一份面向用户的最终回答。\n\n"
        f"用户目标：{goal}\n\n"
        "成员成果：\n" + ("\n".join(parts) or "（无）") + "\n\n"
        + gate_block
        + requirements
    )


def _fallback_summary(goal: str, tasks: list[TeamTask]) -> str:
    lines = ["## 多 Agent 协作结果", "", f"**目标**：{goal}", ""]
    for task in tasks:
        if task.status == "completed" and task.result:
            lines.extend([f"### {task.id} · {task.subject}", _clip(task.result, 2000), ""])
        else:
            reason = task.error or "未产出结果"
            lines.extend([f"### {task.id} · {task.subject}（{task.status}）", _clip(reason, 500), ""])
    return "\n".join(lines).strip()


def _emit_text(emit: EventCallback, text: str, chunk: int = 200) -> None:
    for idx in range(0, len(text), chunk):
        emit("message/delta", {"text": text[idx : idx + chunk]})


async def _synthesize(
    *,
    goal: str,
    tasks: list[TeamTask],
    context: RuntimeContext,
    config: AgentTeamConfig,
    session_id: str,
    emit: EventCallback,
    timeout_s: int = 300,
    verdict: str = "",
    gate_failures: list[str] | None = None,
) -> tuple[str, str, str, str]:
    """队长汇总流式输出到主气泡；失败按故障切换策略换模型，最终仍失败则拼接兜底。

    返回（正文, 推理, 结束原因, 队长实际使用的模型名）。
    """
    captain_params = team_member_params(config, context)
    base_context = replace(
        context,
        model_params=captain_params,
        # 队长读取与成员相同的主会话工作区
        workspace_dir=workspace_display(session_id, context.workspace_dir),
        system_prompt=(
            (context.system_prompt or "你是一个专业的智能助手。")
            + "\n\n【多 Agent 团队队长】你负责汇总团队成员的成果，输出面向用户的最终回答。"
            "综合而非简单拼接：突出结论、证据、风险与下一步。"
        ),
        patches=(),
        mcp_server_names=(),
        plugin_prompt="",
        plugin_tools=(),
        access_mode="readonly",
    )
    policy = failover_policy(config)
    candidates: list[Candidate] = [
        Candidate(params=captain_params, label="队长模型", role="primary")
    ]
    if policy.enabled and context.session_factory is not None:
        try:
            with context.session_factory() as db:
                candidates = failover_candidates(
                    db, config, captain_params, primary_label="队长模型"
                )
        except Exception:  # noqa: BLE001 - 备用模型读取失败不影响汇总
            logger.exception("读取队长备用模型失败，仅使用主模型")

    prompt = _synthesis_prompt(goal, tasks, verdict, gate_failures)
    attempt_seq = {"n": 0}

    async def _attempt(cand: Candidate) -> Any:
        # 切换模型重试前清空已流出的半截正文，避免与新一轮内容叠加
        if attempt_seq["n"]:
            emit("message/reset", {})
        attempt_seq["n"] += 1
        attempt_context = replace(base_context, model_params=cand.params)
        runtime = LocalHarnessRuntime(attempt_context)
        try:
            result = await runtime.run(
                f"{session_id}:team:captain",
                [{"type": "text", "text": prompt}],
                on_event=emit,
            )
        finally:
            await runtime.close()
        if result.finish_reason == "error" or not result.final_response.strip():
            raise RuntimeError("队长汇总未产出有效回答")
        return result

    try:
        result, used, _trace = await run_with_failover(
            _attempt,
            candidates,
            policy,
            on_event=lambda event, payload: emit(event, payload),
            classify=_member_failover_classifier,
            attempt_timeout=float(max(60, timeout_s)),
        )
        return (
            result.final_response,
            result.reasoning,
            result.finish_reason or "completed",
            used.params.model,
        )
    except Exception as exc:  # noqa: BLE001 - 汇总失败必须兜底
        logger.warning("队长汇总失败，使用拼接兜底: %s", exc)
        text = _fallback_summary(goal, tasks)
        # 汇总可能已流出部分内容，先清空正文再输出兜底结果，避免重复
        emit("message/reset", {})
        _emit_text(emit, text)
        return text, "", "completed", captain_params.model


# ------------------------------------------------------------------ 对外入口
async def run_team(
    session_id: str,
    run_id: str,
    blocks: list[ContentBlock],
    context: RuntimeContext,
    config: AgentTeamConfig,
    emit: EventCallback,
) -> TeamOutcome:
    """执行一次完整多 Agent 协作，返回最终回答与团队快照。"""
    text_parts = [
        str(block.get("text") or "")
        for block in blocks
        if isinstance(block, dict) and block.get("type") == "text"
    ]
    raw_text = "\n".join(part for part in text_parts if part)
    _, goal = should_activate_team(config, raw_text)

    team_id = uuid.uuid4().hex
    started_ms = int(time.time() * 1000)
    started_perf = time.perf_counter()
    emit("team/status", {"phase": "planning"})

    plan, warning = await plan_team(goal, config, context.model_params)
    team_params = team_member_params(config, context)
    # 规划阶段先展示团队模型；任务执行时按成员模式（独立 / 路由）动态刷新
    for member in plan.members:
        member.model = team_params.model
    strategy = (getattr(config, "routing_strategy", "quality") or "quality").strip()
    failover_on = failover_policy(config).enabled
    captain_model = team_params.model

    state = build_team_state(
        team_id,
        run_id,
        session_id,
        goal,
        "planning",
        plan.members,
        plan.tasks,
        started_ms,
        team_name=plan.team_name,
        plan_source=plan.source,
        plan_warning=warning,
        routing_strategy=strategy,
        failover_enabled=failover_on,
        captain_model=captain_model,
    )
    save_team_state(context.session_factory, state)
    emit("team/created", {"team": state})
    if warning:
        emit("team/status", {"phase": "planning", "message": warning})

    def snapshot() -> None:
        nonlocal state
        state = build_team_state(
            team_id,
            run_id,
            session_id,
            goal,
            "executing",
            plan.members,
            plan.tasks,
            started_ms,
            team_name=plan.team_name,
            plan_source=plan.source,
            plan_warning=warning,
            routing_strategy=strategy,
            failover_enabled=failover_on,
            captain_model=captain_model,
        )
        save_team_state(context.session_factory, state)
        emit("team/snapshot", {"team": state})

    # 质量门禁：验证/审查失败即未通过；团队整体状态仍按任务完成情况判定
    gate_failures: list[str] = []
    verdict = ""
    final_text = ""
    reasoning = ""
    finish = "completed"
    try:
        emit("team/status", {"phase": "executing"})
        await _execute_tasks(
            plan=plan,
            goal=goal,
            context=context,
            config=config,
            session_id=session_id,
            emit=emit,
            snapshot=snapshot,
            blocks=blocks,
        )
        emit("team/status", {"phase": "synthesizing"})
        gate_failures, verdict = _gate_result(plan.tasks, quality_gate_enabled(config))
        final_text, reasoning, finish, captain_model = await _synthesize(
            goal=goal,
            tasks=plan.tasks,
            context=context,
            config=config,
            session_id=session_id,
            emit=emit,
            timeout_s=int(config.task_timeout_s or 300),
            verdict=verdict,
            gate_failures=gate_failures,
        )
        emit("team/model", {"role": "captain", "model": captain_model})
    except asyncio.CancelledError:
        # 用户停止运行：任务被直接取消，必须自行落库终态，
        # 否则看板/面板会一直停留在「运行中」，直到下次服务重启才被收尾。
        logger.info("多 Agent 团队运行 %s 已被用户取消", team_id)
        for task in plan.tasks:
            if task.status in ("pending", "in_progress"):
                task.status = "failed"
                task.error = "运行已被用户取消"
        for member in plan.members:
            if member.status == "working":
                member.status = "error"
                member.task_id = None
        cancelled_duration = int((time.perf_counter() - started_perf) * 1000)
        state = build_team_state(
            team_id,
            run_id,
            session_id,
            goal,
            "failed",
            plan.members,
            plan.tasks,
            started_ms,
            team_name=plan.team_name,
            plan_source=plan.source,
            plan_warning=warning,
            ended_at=int(time.time() * 1000),
            duration_ms=cancelled_duration,
            routing_strategy=strategy,
            failover_enabled=failover_on,
            captain_model=captain_model,
        )
        save_team_state(context.session_factory, state)
        emit("team/status", {"phase": "failed", "message": "运行已被用户取消"})
        emit("team/snapshot", {"team": state})
        raise
    except Exception as exc:  # noqa: BLE001 - 调度异常也要给出可读结果
        logger.exception("多 Agent 任务调度异常")
        for task in plan.tasks:
            if task.status in ("pending", "in_progress"):
                task.status = "failed"
                task.error = _clip(f"调度异常: {exc}", 300)
        emit("team/status", {"phase": "synthesizing"})
        gate_failures, verdict = _gate_result(plan.tasks, quality_gate_enabled(config))
        final_text, reasoning, finish, captain_model = await _synthesize(
            goal=goal,
            tasks=plan.tasks,
            context=context,
            config=config,
            session_id=session_id,
            emit=emit,
            timeout_s=int(config.task_timeout_s or 300),
            verdict=verdict,
            gate_failures=gate_failures,
        )
        emit("team/model", {"role": "captain", "model": captain_model})

    completed = sum(1 for task in plan.tasks if task.status == "completed")
    phase = "completed" if completed > 0 else "failed"
    duration_ms = int((time.perf_counter() - started_perf) * 1000)
    state = build_team_state(
        team_id,
        run_id,
        session_id,
        goal,
        phase,
        plan.members,
        plan.tasks,
        started_ms,
        team_name=plan.team_name,
        plan_source=plan.source,
        plan_warning=warning,
        ended_at=int(time.time() * 1000),
        duration_ms=duration_ms,
        verdict=verdict,
        gate_failures=gate_failures,
        routing_strategy=strategy,
        failover_enabled=failover_on,
        captain_model=captain_model,
    )
    save_team_state(context.session_factory, state)
    emit("team/status", {"phase": phase, "message": f"任务完成 {completed}/{len(plan.tasks)}"})
    emit("team/snapshot", {"team": state})
    return TeamOutcome(
        final_response=final_text,
        reasoning=reasoning,
        finish_reason=finish,
        team_state=state,
    )


def latest_team_state(db: Session, session_id: str) -> dict[str, Any] | None:
    """读取会话最近一次团队快照，供前端切页/刷新恢复。"""
    row = (
        db.query(AgentTeamRun)
        .filter(AgentTeamRun.session_id == session_id)
        .order_by(AgentTeamRun.created_at.desc())
        .first()
    )
    return row.state if row is not None else None


# ------------------------------------------------------------------ 团队看板
_TASK_STATUSES = ("pending", "in_progress", "completed", "failed", "skipped")


def team_summary(row: AgentTeamRun, session_title: str = "") -> dict[str, Any]:
    """把一条团队运行记录压成看板列表项（不含成员/任务明细，避免列表过重）。"""
    state = row.state if isinstance(row.state, dict) else {}
    tasks = [task for task in (state.get("tasks") or []) if isinstance(task, dict)]
    members = [member for member in (state.get("members") or []) if isinstance(member, dict)]
    counts = {status: 0 for status in _TASK_STATUSES}
    for task in tasks:
        status = str(task.get("status") or "pending")
        counts[status] = counts.get(status, 0) + 1
    return {
        "team_id": row.id,
        "session_id": row.session_id,
        "run_id": row.run_id,
        "session_title": session_title,
        "team_name": state.get("team_name") or "协作团队",
        "goal": row.goal or state.get("goal") or "",
        "status": row.status or state.get("status") or "running",
        "phase": state.get("phase") or "",
        "plan_source": state.get("plan_source") or "",
        "member_count": len(members),
        "task_total": len(tasks),
        "task_completed": counts.get("completed", 0),
        "task_failed": counts.get("failed", 0),
        "task_active": counts.get("in_progress", 0),
        "started_at": state.get("started_at") or 0,
        "ended_at": state.get("ended_at"),
        "duration_ms": state.get("duration_ms"),
        "updated_at": row.updated_at,
        # 0.1.1：列表层也带上路由策略与故障切换概览，便于开放平台/MCP 直接消费
        "captain_model": state.get("captain_model") or "",
        "routing_strategy": state.get("routing_strategy") or "",
        "failover_enabled": bool(state.get("failover_enabled")),
        "failover_count": len(state.get("failover_trace") or []),
    }


def list_team_runs(
    db: Session, *, username: str | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    """最近团队运行列表；非 admin 只看到自己（或历史无归属）会话的团队。"""
    from ..models import ChatSession

    query = db.query(AgentTeamRun, ChatSession.title, ChatSession.user_id).outerjoin(
        ChatSession, ChatSession.id == AgentTeamRun.session_id
    )
    if username and username != "admin":
        query = query.filter(
            (ChatSession.user_id.is_(None)) | (ChatSession.user_id == username)
        )
    rows = (
        query.order_by(AgentTeamRun.updated_at.desc())
        .limit(max(1, min(int(limit or 50), 200)))
        .all()
    )
    return [team_summary(row, title or "") for row, title, _ in rows]


def get_team_state(db: Session, team_id: str) -> dict[str, Any] | None:
    """按 team_id 读取完整团队快照。"""
    row = db.get(AgentTeamRun, team_id)
    return row.state if row is not None else None


# 成员会话回放的轨迹条目上限：防止极端长跑导致响应体过大
_MEMBER_TRANSCRIPT_MAX_ITEMS = 4000


def build_member_transcript(
    db: Session, team_id: str, member_name: str
) -> dict[str, Any] | None:
    """聚合某个成员在一次团队运行中的完整会话：任务提示 + 推理/输出 + 工具调用 + 最终产出。

    数据来源是团队运行期间落库的轨迹事件（agent/prompt、agent/delta、agent/tool、
    agent/error），因此不新增会话表，也不污染用户会话列表。
    """
    row = db.get(AgentTeamRun, team_id)
    if row is None:
        return None
    state = row.state or {}
    members = state.get("members") or []
    member = next(
        (item for item in members if str(item.get("name") or "") == member_name), None
    )
    if member is None:
        return None

    from ..models import TraceEvent

    events = (
        db.query(TraceEvent.event_type, TraceEvent.payload)
        .filter(
            TraceEvent.session_id == row.session_id,
            TraceEvent.run_id == row.run_id,
            TraceEvent.event_type.in_(
                ("agent/prompt", "agent/delta", "agent/tool", "agent/error")
            ),
        )
        .order_by(TraceEvent.id)
        .all()
    )

    items: list[dict[str, Any]] = []
    prompt = ""
    task_id = str(member.get("task_id") or "")
    task_subject = ""
    truncated = False
    for event_type, payload in events:
        if not isinstance(payload, dict):
            continue
        if str(payload.get("member") or "") != member_name:
            continue
        if event_type == "agent/prompt":
            prompt = str(payload.get("prompt") or "")
            task_id = str(payload.get("task_id") or task_id)
            task_subject = str(payload.get("subject") or task_subject)
            continue
        if event_type == "agent/delta":
            text = str(payload.get("text") or "")
            if not text:
                continue
            kind = "reasoning" if payload.get("kind") == "reasoning" else "content"
            # 相邻同类型增量合并，避免几千条碎片条目
            if items and items[-1].get("kind") == kind:
                items[-1]["text"] = str(items[-1].get("text") or "") + text
            else:
                items.append({"kind": kind, "text": text})
        elif event_type == "agent/tool":
            items.append(
                {
                    "kind": "tool",
                    "phase": str(payload.get("phase") or ""),
                    "tool": str(payload.get("tool") or ""),
                    "content": _clip(
                        str(payload.get("content") or payload.get("arguments") or ""), 4000
                    ),
                    "is_error": bool(payload.get("is_error")),
                }
            )
        elif event_type == "agent/error":
            items.append(
                {
                    "kind": "error",
                    "text": _clip(
                        str(
                            payload.get("error")
                            or payload.get("message")
                            or payload.get("content")
                            or ""
                        ),
                        2000,
                    ),
                }
            )
        else:
            continue
        if len(items) >= _MEMBER_TRANSCRIPT_MAX_ITEMS:
            truncated = True
            break

    # 旧版本运行没有 agent/prompt 事件：用团队任务里的分配信息兜底
    if not task_id or not task_subject:
        for task in state.get("tasks") or []:
            if str(task.get("assignee") or "") != member_name:
                continue
            if not task_id:
                task_id = str(task.get("id") or "")
            if not task_subject:
                task_subject = str(task.get("subject") or "")
            break

    return {
        "team_id": row.id,
        "team_name": str(state.get("team_name") or "协作团队"),
        "goal": str(state.get("goal") or ""),
        "member": member_name,
        "role": str(member.get("role") or ""),
        "status": str(member.get("status") or ""),
        "model": str(member.get("model") or ""),
        "model_mode": str(member.get("model_mode") or "inherit"),
        "model_reason": str(member.get("model_reason") or ""),
        "failover": list(member.get("failover") or []),
        "task_id": task_id or None,
        "task_subject": task_subject,
        "prompt": prompt,
        "output": str(member.get("output") or ""),
        "items": items,
        "truncated": truncated,
        "started_at": state.get("started_at"),
    }
