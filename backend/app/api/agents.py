"""智能体生成与发布 API：一句话生成配置、创建智能体、发布与凭证管理。"""
from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core import agent_copilot, agent_factory
from ..core.security import require_auth
from ..database import get_db
from ..models import (
    AgentCallLog,
    AgentDeployment,
    AgentFeedback,
    AgentVersion,
    Preset,
)
from ..schemas import (
    AgentCallItem,
    AgentCanaryIn,
    AgentConflictOut,
    AgentCopilotConfigIn,
    AgentCreateIn,
    AgentCreatedOut,
    AgentDeploymentOut,
    AgentGenerateIn,
    AgentGenerateOut,
    AgentInstructionIn,
    AgentInstructionOut,
    AgentSandboxIn,
    AgentSandboxOut,
    AgentSecretOut,
    AgentStatsItem,
    AgentStatsOut,
    AgentUpdateIn,
    AgentVersionOut,
)

router = APIRouter(prefix="/api/agents", tags=["agents"])


def _deployment_out(
    db: Session, row: AgentDeployment, preset: Preset | None = None
) -> AgentDeploymentOut:
    if preset is None:
        preset = db.get(Preset, row.preset_id)
    return AgentDeploymentOut(
        agent_id=row.agent_id,
        preset_id=row.preset_id,
        name=row.name,
        description=row.description,
        enabled=row.enabled,
        api_key=row.api_key,
        widget_token=row.widget_token,
        appearance=dict(row.appearance or {}),
        allowed_origins=list(row.allowed_origins or []),
        rate_limit_per_minute=row.rate_limit_per_minute,
        access_mode=row.access_mode or "workspace",
        web_search=bool(row.web_search),
        current_version_id=row.current_version_id,
        canary_version_id=row.canary_version_id,
        canary_percent=row.canary_percent,
        call_count=row.call_count,
        message_count=row.message_count,
        last_used_at=row.last_used_at,
        created_at=row.created_at,
        created_by=row.created_by,
        preset_name=preset.name if preset else "",
        preset_mode=preset.mode if preset else "standard",
        preset_kb_name=preset.kb_dataset_name if preset else None,
    )


def _get(db: Session, agent_id: str) -> AgentDeployment:
    row = (
        db.query(AgentDeployment)
        .filter(AgentDeployment.agent_id == agent_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="智能体不存在或尚未发布")
    return row


def _preset_snapshot(preset: Preset) -> dict:
    """生成可回滚的预设配置快照。"""
    return {
        "description": preset.description,
        "system_prompt": preset.system_prompt,
        "mode": preset.mode,
        "mcp_server_ids": (
            list(preset.mcp_server_ids) if preset.mcp_server_ids is not None else None
        ),
        "plugin_ids": list(preset.plugin_ids) if preset.plugin_ids is not None else None,
        "skill_ids": list(preset.skill_ids) if preset.skill_ids is not None else None,
        "kb_dataset_id": preset.kb_dataset_id,
        "kb_dataset_name": preset.kb_dataset_name,
        "suggest_enabled": preset.suggest_enabled,
        "citation_enabled": preset.citation_enabled,
        "model_config_id": preset.model_config_id,
    }


def _materialize_version(db: Session, row: AgentDeployment, version: AgentVersion) -> Preset:
    """把版本快照物化为隐藏预设，供灰度会话独立运行。"""
    snapshot = dict(version.snapshot or {})
    mode = str(snapshot.get("mode") or "standard")
    if mode not in agent_factory.VALID_MODES:
        mode = "standard"
    preset = Preset(
        name=agent_factory._unique_preset_name(
            db, f"{row.name} · 灰度 {version.label}"
        ),
        description=str(snapshot.get("description") or "")[:256],
        system_prompt=str(snapshot.get("system_prompt") or ""),
        mode=mode,
        mcp_server_ids=snapshot.get("mcp_server_ids"),
        plugin_ids=snapshot.get("plugin_ids"),
        skill_ids=snapshot.get("skill_ids"),
        kb_dataset_id=snapshot.get("kb_dataset_id"),
        kb_dataset_name=snapshot.get("kb_dataset_name"),
        suggest_enabled=bool(snapshot.get("suggest_enabled")),
        citation_enabled=bool(snapshot.get("citation_enabled", True)),
        model_config_id=snapshot.get("model_config_id"),
        hidden=True,
        origin="studio",
    )
    db.add(preset)
    db.flush()
    return preset


def _normalize_origins(values: list[str]) -> list[str]:
    """域名白名单归一化：允许填完整 URL，统一保存 origin（协议+主机+端口）。"""
    result: list[str] = []
    for raw in values:
        text = (raw or "").strip().rstrip("/")
        if not text:
            continue
        if "://" not in text:
            text = f"https://{text}"
        parsed = urlparse(text)
        if not parsed.hostname:
            continue
        origin = f"{parsed.scheme}://{parsed.netloc}".lower()
        if origin not in result:
            result.append(origin)
    return result


@router.get("/catalog")
def get_catalog(db: Session = Depends(get_db)) -> dict:
    """能力目录：生成配置与编辑页共用的 MCP / 插件 / 技能 / 知识库列表。"""
    catalog = agent_factory.capability_catalog(db)
    catalog["appearance"] = agent_factory.DEFAULT_APPEARANCE
    return catalog


# --------------------------------------------------------------------------- #
# 配置工作台的 AI 能力
# 当前由 agent_copilot 提供 Mock 推演，接口协议稳定，可平滑替换为大模型实现。
# --------------------------------------------------------------------------- #
@router.post("/assistant/instruction", response_model=AgentInstructionOut)
def assistant_instruction(
    body: AgentInstructionIn,
    db: Session = Depends(get_db),
) -> AgentInstructionOut:
    """自然语言指令 → 配置补丁（提示词 / 工作流 / 能力绑定）。"""
    result = agent_copilot.refine_config(db, body.instruction, body.config)
    return AgentInstructionOut(**result)


@router.post("/assistant/conflicts", response_model=AgentConflictOut)
def assistant_conflicts(
    body: AgentCopilotConfigIn,
    db: Session = Depends(get_db),
) -> AgentConflictOut:
    """审查完整配置，返回逻辑冲突与一键修复补丁。"""
    return AgentConflictOut(**agent_copilot.detect_conflicts(db, body.config))


@router.post("/assistant/sandbox", response_model=AgentSandboxOut)
def assistant_sandbox(
    body: AgentSandboxIn,
    db: Session = Depends(get_db),
) -> AgentSandboxOut:
    """伴生沙箱：基于最新配置的静默测试回复。"""
    return AgentSandboxOut(**agent_copilot.sandbox_reply(db, body.config, body.question))


@router.post("/generate", response_model=AgentGenerateOut)
async def generate_agent(
    body: AgentGenerateIn,
    db: Session = Depends(get_db),
) -> AgentGenerateOut:
    """自然语言 → 结构化配置。模型不可用时自动按关键词匹配平台能力。"""
    forced_ids: list[str] = []
    forced_names: list[str] = []
    notes: list[str] = []
    if body.mcp and body.mcp.url.strip():
        try:
            mcp_id, mcp_name, notes = await agent_factory.ensure_platform_mcp(
                db, body.mcp.name, body.mcp.url, body.mcp.token
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        forced_ids.append(mcp_id)
        forced_names.append(mcp_name)
    prompt = body.prompt.strip()
    if forced_names:
        prompt += (
            f"\n\n平台已接入 MCP 服务：{'、'.join(forced_names)}，"
            "必须将其绑定到智能体并优先使用其工具。"
        )
    result = await agent_factory.generate_agent_config(
        db,
        prompt,
        forced_mcp_ids=forced_ids,
        forced_model_id=body.model_config_id,
        forced_plugin_ids=body.plugin_ids,
        forced_skill_ids=body.skill_ids,
        forced_kb_id=body.kb_dataset_id,
    )
    return AgentGenerateOut(
        config=result["config"], warnings=notes + result["warnings"]
    )


@router.post("/generate-from-files", response_model=AgentGenerateOut)
async def generate_agent_from_files(
    prompt: str = Form(""),
    mcp_url: str = Form(""),
    mcp_token: str = Form(""),
    mcp_name: str = Form(""),
    model_config_id: str = Form(""),
    plugin_ids: list[str] = Form(default=[]),
    skill_ids: list[str] = Form(default=[]),
    kb_dataset_id: str = Form(""),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> AgentGenerateOut:
    """上传文档/图片生成智能体：抽取附件文本后按同一套生成流程产出配置。"""
    forced_ids: list[str] = []
    forced_names: list[str] = []
    notes: list[str] = []
    if mcp_url.strip():
        try:
            mcp_id, mcp_name, notes = await agent_factory.ensure_platform_mcp(
                db, mcp_name, mcp_url, mcp_token
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        forced_ids.append(mcp_id)
        forced_names.append(mcp_name)
    try:
        result = await agent_factory.generate_agent_config_from_uploads(
            db,
            prompt,
            files,
            forced_mcp_ids=forced_ids,
            forced_mcp_names=forced_names,
            forced_model_id=model_config_id or None,
            forced_plugin_ids=plugin_ids,
            forced_skill_ids=skill_ids,
            forced_kb_id=kb_dataset_id or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return AgentGenerateOut(
        config=result["config"], warnings=notes + result["warnings"]
    )


@router.post("", response_model=AgentCreatedOut, status_code=201)
def create_agent(
    body: AgentCreateIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentCreatedOut:
    """确认生成配置后创建智能体（保存为 Preset 并生成发布凭证）。"""
    name = str(body.config.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="智能体名称不能为空")
    preset, deployment = agent_factory.create_agent(db, body.config, username)
    return AgentCreatedOut(
        preset_id=preset.id, deployment=_deployment_out(db, deployment)
    )


@router.get("", response_model=list[AgentDeploymentOut])
def list_agents(db: Session = Depends(get_db)) -> list[AgentDeploymentOut]:
    # 一次 join 取回预设信息，避免列表逐条查询造成 N+1
    rows = (
        db.query(AgentDeployment, Preset)
        .outerjoin(Preset, Preset.id == AgentDeployment.preset_id)
        .order_by(AgentDeployment.created_at.desc())
        .all()
    )
    return [_deployment_out(db, row, preset) for row, preset in rows]


@router.get("/{agent_id}", response_model=AgentDeploymentOut)
def get_agent(agent_id: str, db: Session = Depends(get_db)) -> AgentDeploymentOut:
    return _deployment_out(db, _get(db, agent_id))


@router.post("/{agent_id}/clone", response_model=AgentDeploymentOut, status_code=201)
def clone_agent(
    agent_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentDeploymentOut:
    """一键克隆：复制底层预设 + 发布记录，生成独立凭证的新智能体。"""
    row = _get(db, agent_id)
    source = db.get(Preset, row.preset_id)
    name = agent_factory._unique_preset_name(db, f"{row.name}-副本")
    preset = Preset(
        name=name,
        description=source.description if source else row.description,
        system_prompt=source.system_prompt if source else "",
        mode=source.mode if source else "standard",
        mcp_server_ids=(
            list(source.mcp_server_ids)
            if source and source.mcp_server_ids is not None
            else None
        ),
        plugin_ids=(
            list(source.plugin_ids)
            if source and source.plugin_ids is not None
            else None
        ),
        skill_ids=(
            list(source.skill_ids) if source and source.skill_ids is not None else None
        ),
        kb_dataset_id=source.kb_dataset_id if source else None,
        kb_dataset_name=source.kb_dataset_name if source else None,
        suggest_enabled=bool(source.suggest_enabled) if source else False,
        citation_enabled=bool(source.citation_enabled) if source else True,
        model_config_id=source.model_config_id if source else None,
        origin="studio",
    )
    db.add(preset)
    db.flush()

    appearance = dict(row.appearance or {})
    appearance["assistant_name"] = name
    clone = AgentDeployment(
        agent_id=agent_factory._unique_agent_id(db),
        preset_id=preset.id,
        name=name,
        description=row.description,
        created_by=username,
        enabled=True,
        api_key=f"wxk_{secrets.token_hex(20)}",
        widget_token=f"wwd_{secrets.token_hex(20)}",
        appearance=appearance,
        allowed_origins=list(row.allowed_origins or []),
        rate_limit_per_minute=row.rate_limit_per_minute,
        access_mode=row.access_mode or "workspace",
        web_search=bool(row.web_search),
    )
    db.add(clone)
    db.commit()
    db.refresh(clone)
    return _deployment_out(db, clone, preset)


@router.get("/{agent_id}/versions", response_model=list[AgentVersionOut])
def list_versions(agent_id: str, db: Session = Depends(get_db)) -> list[AgentVersion]:
    _get(db, agent_id)
    return (
        db.query(AgentVersion)
        .filter(AgentVersion.agent_id == agent_id)
        .order_by(AgentVersion.created_at.desc())
        .all()
    )


@router.post("/{agent_id}/versions", response_model=AgentVersionOut, status_code=201)
def create_version(
    agent_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentVersion:
    """把当前预设配置固化为一个可回滚的版本快照。"""
    row = _get(db, agent_id)
    preset = db.get(Preset, row.preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail="底层预设不存在")
    count = db.query(AgentVersion).filter(AgentVersion.agent_id == agent_id).count()
    version = AgentVersion(
        agent_id=agent_id,
        label=f"v{count + 1}",
        snapshot=_preset_snapshot(preset),
        created_by=username,
    )
    db.add(version)
    db.flush()
    row.current_version_id = version.id
    db.commit()
    db.refresh(version)
    return version


@router.post(
    "/{agent_id}/versions/{version_id}/rollback", response_model=AgentDeploymentOut
)
def rollback_version(
    agent_id: str,
    version_id: str,
    db: Session = Depends(get_db),
) -> AgentDeploymentOut:
    """回滚到指定版本：把快照写回线上预设，并清除灰度配置。"""
    row = _get(db, agent_id)
    version = db.get(AgentVersion, version_id)
    if version is None or version.agent_id != agent_id:
        raise HTTPException(status_code=404, detail="版本不存在")
    preset = db.get(Preset, row.preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail="底层预设不存在")
    agent_factory.apply_preset_config(db, preset, dict(version.snapshot or {}))
    row.current_version_id = version.id
    row.canary_version_id = None
    row.canary_percent = 0
    db.commit()
    db.refresh(row)
    return _deployment_out(db, row, preset)


@router.put("/{agent_id}/canary", response_model=AgentDeploymentOut)
def set_canary(
    agent_id: str,
    body: AgentCanaryIn,
    db: Session = Depends(get_db),
) -> AgentDeploymentOut:
    """设置灰度版本与流量比例；version_id 为空或比例 0 表示关闭灰度。"""
    row = _get(db, agent_id)
    if not body.version_id or body.percent <= 0:
        row.canary_version_id = None
        row.canary_percent = 0
        db.commit()
        db.refresh(row)
        return _deployment_out(db, row)

    version = db.get(AgentVersion, body.version_id)
    if version is None or version.agent_id != agent_id:
        raise HTTPException(status_code=404, detail="版本不存在")
    if not version.runtime_preset_id:
        preset = _materialize_version(db, row, version)
        version.runtime_preset_id = preset.id
    row.canary_version_id = version.id
    row.canary_percent = max(1, min(100, int(body.percent)))
    db.commit()
    db.refresh(row)
    return _deployment_out(db, row)


@router.get("/{agent_id}/calls", response_model=list[AgentCallItem])
def list_calls(
    agent_id: str,
    date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AgentCallLog]:
    """按天钻取调用明细：问题、通道、耗时、token 与状态。"""
    _get(db, agent_id)
    try:
        day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="日期格式应为 YYYY-MM-DD") from exc
    return (
        db.query(AgentCallLog)
        .filter(
            AgentCallLog.agent_id == agent_id,
            AgentCallLog.created_at >= day,
            AgentCallLog.created_at < day + timedelta(days=1),
        )
        .order_by(AgentCallLog.created_at.desc())
        .limit(limit)
        .all()
    )


@router.put("/{agent_id}", response_model=AgentDeploymentOut)
def update_agent(
    agent_id: str,
    body: AgentUpdateIn,
    db: Session = Depends(get_db),
) -> AgentDeploymentOut:
    row = _get(db, agent_id)
    preset = db.get(Preset, row.preset_id)

    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="智能体名称不能为空")
        if preset is not None and name != preset.name:
            exists = (
                db.query(Preset)
                .filter(Preset.name == name, Preset.id != preset.id)
                .first()
            )
            if exists:
                raise HTTPException(status_code=409, detail=f"名称已存在: {name}")
            preset.name = name
        row.name = name

    if body.description is not None:
        row.description = body.description[:512]
        if preset is not None:
            preset.description = body.description[:256]

    if body.enabled is not None:
        row.enabled = body.enabled

    if body.appearance is not None:
        appearance = dict(row.appearance or {})
        appearance.update(body.appearance)
        appearance["position"] = (
            "bottom-left"
            if appearance.get("position") == "bottom-left"
            else "bottom-right"
        )
        try:
            appearance["width"] = max(300, min(560, int(appearance.get("width") or 384)))
            appearance["height"] = max(420, min(860, int(appearance.get("height") or 600)))
        except (TypeError, ValueError):
            appearance["width"], appearance["height"] = 384, 600
        row.appearance = appearance

    if body.allowed_origins is not None:
        row.allowed_origins = _normalize_origins(body.allowed_origins)

    if body.rate_limit_per_minute is not None:
        # 0 表示关闭限流；上限 10000 防止误填超大值
        row.rate_limit_per_minute = max(0, min(10000, int(body.rate_limit_per_minute)))

    if body.access_mode is not None:
        if body.access_mode not in ("readonly", "workspace", "full"):
            raise HTTPException(status_code=400, detail="运行权限仅支持 readonly / workspace / full")
        row.access_mode = body.access_mode

    if body.web_search is not None:
        row.web_search = bool(body.web_search)

    if preset is not None:
        # exclude_unset 保留「显式传 null」的字段，才能把知识库等配置清空
        preset_payload = body.model_dump(
            exclude_unset=True,
            exclude={
                "name",
                "description",
                "enabled",
                "appearance",
                "allowed_origins",
                "rate_limit_per_minute",
                "access_mode",
                "web_search",
            },
        )
        if preset_payload:
            agent_factory.apply_preset_config(db, preset, preset_payload)

    db.commit()
    db.refresh(row)
    return _deployment_out(db, row)


@router.post("/{agent_id}/rotate-key", response_model=AgentSecretOut)
def rotate_key(
    agent_id: str,
    kind: str = Query("api", pattern="^(api|widget)$"),
    db: Session = Depends(get_db),
) -> AgentSecretOut:
    """轮换凭证：旧凭证立即失效，可用于泄漏后的紧急吊销。"""
    row = _get(db, agent_id)
    if kind == "widget":
        row.widget_token = f"wwd_{secrets.token_hex(20)}"
        value = row.widget_token
    else:
        row.api_key = f"wxk_{secrets.token_hex(20)}"
        value = row.api_key
    db.commit()
    return AgentSecretOut(kind=kind, value=value)


@router.delete("/{agent_id}", status_code=204)
def delete_agent(agent_id: str, db: Session = Depends(get_db)) -> None:
    """吊销并删除发布记录；底层 Agent 预设保留，仍可在平台内继续使用。"""
    row = _get(db, agent_id)
    versions = db.query(AgentVersion).filter(AgentVersion.agent_id == agent_id).all()
    for version in versions:
        if version.runtime_preset_id:
            hidden = db.get(Preset, version.runtime_preset_id)
            if hidden is not None:
                db.delete(hidden)
    db.query(AgentVersion).filter(AgentVersion.agent_id == agent_id).delete(
        synchronize_session=False
    )
    db.query(AgentFeedback).filter(AgentFeedback.agent_id == agent_id).delete(
        synchronize_session=False
    )
    db.query(AgentCallLog).filter(AgentCallLog.agent_id == agent_id).delete(
        synchronize_session=False
    )
    db.delete(row)
    db.commit()


@router.get("/{agent_id}/stats", response_model=AgentStatsOut)
def get_stats(agent_id: str, db: Session = Depends(get_db)) -> AgentStatsOut:
    row = _get(db, agent_id)
    now = datetime.now(UTC)
    start = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    # 数据库侧按天 + 状态聚合，避免把大量调用日志全部读入内存
    grouped = (
        db.query(
            func.date(AgentCallLog.created_at).label("day"),
            AgentCallLog.status,
            func.count().label("cnt"),
            func.sum(AgentCallLog.tokens).label("tokens"),
            func.sum(AgentCallLog.latency_ms).label("latency"),
        )
        .filter(
            AgentCallLog.agent_id == agent_id,
            AgentCallLog.created_at >= start,
        )
        .group_by("day", AgentCallLog.status)
        .all()
    )
    buckets: dict[str, dict[str, int]] = {}
    for offset in range(7):
        day = (start + timedelta(days=offset)).date().isoformat()
        buckets[day] = {
            "total": 0,
            "success": 0,
            "failed": 0,
            "tokens": 0,
            "latency": 0,
        }
    for day, status, count, tokens, latency in grouped:
        bucket = buckets.get(str(day))
        if bucket is None:
            continue
        bucket["total"] += count
        bucket["tokens"] += int(tokens or 0)
        bucket["latency"] += int(latency or 0)
        if status == "ok":
            bucket["success"] += count
        else:
            bucket["failed"] += count

    total = sum(item["total"] for item in buckets.values())
    success = sum(item["success"] for item in buckets.values())
    total_tokens = sum(item["tokens"] for item in buckets.values())
    total_latency = sum(item["latency"] for item in buckets.values())
    today = now.date().isoformat()

    feedback_rows = (
        db.query(AgentFeedback.rating, func.count().label("cnt"))
        .filter(
            AgentFeedback.agent_id == agent_id,
            AgentFeedback.created_at >= start,
        )
        .group_by(AgentFeedback.rating)
        .all()
    )
    feedback = {int(rating): int(cnt) for rating, cnt in feedback_rows}
    up, down = feedback.get(1, 0), feedback.get(-1, 0)

    top_questions = [
        (question or "")[:80]
        for question, _count in (
            db.query(AgentCallLog.question, func.count().label("cnt"))
            .filter(
                AgentCallLog.agent_id == agent_id,
                AgentCallLog.created_at >= start,
                AgentCallLog.question != "",
            )
            .group_by(AgentCallLog.question)
            .order_by(func.count().desc())
            .limit(3)
            .all()
        )
    ]

    return AgentStatsOut(
        call_count=row.call_count,
        message_count=row.message_count,
        last_used_at=row.last_used_at,
        today_calls=buckets.get(today, {}).get("total", 0),
        success_rate=(round(success / total * 100, 1) if total else 0.0),
        total_tokens=total_tokens,
        avg_latency_ms=(round(total_latency / total) if total else 0),
        satisfaction_rate=(
            round(up / (up + down) * 100, 1) if (up + down) else 0.0
        ),
        feedback_up=up,
        feedback_down=down,
        top_questions=top_questions,
        series=[
            AgentStatsItem(
                date=day,
                total=counts["total"],
                success=counts["success"],
                failed=counts["failed"],
                tokens=counts["tokens"],
                avg_latency_ms=(
                    round(counts["latency"] / counts["total"]) if counts["total"] else 0
                ),
            )
            for day, counts in buckets.items()
        ],
    )
