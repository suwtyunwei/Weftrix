"""智能体配置工作台的 AI 能力层。

前端只负责渲染与交互，三类智能化能力全部经过 HTTP 接口：

- :func:`refine_config`   自然语言指令 → 配置补丁（提示词 / 工作流 / 能力绑定）
- :func:`detect_conflicts` 完整配置 → 冲突清单（含一键修复补丁）
- :func:`sandbox_reply`    配置 → 伴生沙箱的静默测试回复

当前实现为确定性的 Mock 推演，不依赖任何外部模型，保证离线可运行、可测试。
后续接入真实大模型时，只需替换本模块的内部实现，接口协议与前端无需改动。
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from .agent_factory import capability_catalog

# 与前端表单字段保持一致的冲突定位标识
TARGET_LABELS: dict[str, str] = {
    "system_prompt": "系统提示词",
    "kb": "知识库",
    "plugin": "插件",
    "citation": "来源引用",
    "suggest": "问题推荐",
    "workflow": "工作流程",
}

_KNOWLEDGE_RE = re.compile(r"知识库|查库|检索资料|根据文档|引用文档|资料库")
_KNOWLEDGE_IN_PROMPT_RE = re.compile(r"知识库|资料|文档|检索|引用")
_TABLE_RE = re.compile(r"excel|表格|报表|xlsx|csv", re.IGNORECASE)
_TABLE_PLUGIN_RE = re.compile(r"excel|表格|报表|数据|office", re.IGNORECASE)

MAX_CONFLICTS = 4


def _as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if item]
    return []


def _enabled_datasets(db: Session) -> list[dict[str, Any]]:
    return [
        row
        for row in capability_catalog(db).get("datasets", [])
        if row.get("enabled", True)
    ]


def _first_plugin(db: Session, pattern: re.Pattern[str]) -> dict[str, Any] | None:
    for row in capability_catalog(db).get("plugins", []):
        if not row.get("enabled", True):
            continue
        text = f"{row.get('name') or ''} {row.get('description') or ''}"
        if pattern.search(text):
            return row
    return None


def _catalog_names(db: Session, group: str, ids: list[str]) -> list[str]:
    rows = capability_catalog(db).get(group, [])
    names: list[str] = []
    for row in rows:
        if row.get("id") in ids and row.get("enabled", True):
            names.append(str(row.get("name") or ""))
    return [name for name in names if name]


def _build_workflow(db: Session, config: dict[str, Any]) -> list[str]:
    """按当前能力组合重建工作流（Mock 推演，可作为大模型输出兜底）。"""
    steps = ["接收用户问题，识别意图与关键约束"]
    kb_name = str(config.get("kb_dataset_name") or "").strip()
    if kb_name or config.get("kb_dataset_id"):
        label = kb_name or "已绑定知识库"
        steps.append(f"检索知识库「{label}」，筛选可引用的依据")
    plugin_names = _catalog_names(db, "plugins", _as_list(config.get("plugin_ids")))
    if plugin_names:
        steps.append(f"调用插件「{'、'.join(plugin_names[:2])}」获取业务数据")
    skill_names = _catalog_names(db, "skills", _as_list(config.get("skill_ids")))
    if skill_names:
        steps.append(f"使用技能「{'、'.join(skill_names[:2])}」完成分析加工")
    steps.append("组织结构化答复，标注来源与风险提示")
    return steps[:5]


def _shorten_prompt(prompt: str) -> str:
    parts = [part.strip() for part in re.split(r"\n{2,}", prompt) if part.strip()]
    if len(parts) <= 2:
        return prompt.strip()[:240]
    return "\n\n".join(parts[:2])


def refine_config(db: Session, instruction: str, config: dict[str, Any]) -> dict[str, Any]:
    """把一句自然语言指令解析为配置补丁。

    TODO(LLM): 接入大模型时，将 instruction 与 config 作为结构化提示词发送，
    并要求模型输出 {"reply", "patch", "notes"}，解析失败再回退到本函数。
    """
    text = instruction.strip()
    cfg = dict(config)
    patch: dict[str, Any] = {}
    notes: list[str] = []
    prompt = str(cfg.get("system_prompt") or "")
    new_prompt = prompt
    lowered = text.lower()

    professional = any(word in text for word in ("专业", "严谨", "正式", "规范", "专家"))
    concise = any(word in text for word in ("简洁", "精简", "简短", "缩短", "凝练"))
    workflow_req = any(word in text for word in ("工作流", "流程", "步骤", "sop", "SOP"))
    knowledge_req = bool(_KNOWLEDGE_RE.search(text)) or "知识库" in text
    table_req = bool(_TABLE_RE.search(lowered))
    question_req = any(word in text for word in ("示例问题", "推荐问题", "引导问题"))
    service_tone = any(word in text for word in ("客服", "话术", "亲切", "耐心"))

    if professional and "【表达规范】" not in new_prompt:
        new_prompt = (
            new_prompt.rstrip()
            + "\n\n【表达规范】回答保持专业、严谨：先给结论，再给依据；"
            "引用数据时注明来源与时间，不确定时明确说明边界。"
        ).strip()
        notes.append("已补充专业表达规范")
    if concise:
        new_prompt = _shorten_prompt(new_prompt)
        notes.append("已精简提示词篇幅")
    if service_tone and "【服务语气】" not in new_prompt:
        new_prompt = (
            new_prompt.rstrip()
            + "\n\n【服务语气】保持耐心、友好，使用用户可理解的语言，避免生硬术语。"
        ).strip()
        notes.append("已调整服务语气")

    if knowledge_req:
        datasets = _enabled_datasets(db)
        if datasets:
            target = datasets[0]
            patch["kb_dataset_id"] = target["id"]
            patch["kb_dataset_name"] = target.get("name") or ""
            patch["citation_enabled"] = True
            patch["suggest_enabled"] = True
            if "【知识库使用】" not in new_prompt:
                new_prompt = (
                    new_prompt.rstrip()
                    + "\n\n【知识库使用】优先检索已绑定知识库，回答时标注引用来源；"
                    "知识库没有覆盖的问题要明确说明，不要编造。"
                ).strip()
            notes.append(f"已绑定知识库「{target.get('name') or ''}」并开启来源引用")
        else:
            notes.append("平台暂无可用知识库，已保留原有能力配置")

    if table_req:
        plugin = _first_plugin(db, _TABLE_PLUGIN_RE)
        plugin_ids = _as_list(cfg.get("plugin_ids"))
        if plugin and plugin["id"] not in plugin_ids:
            patch["plugin_ids"] = [*plugin_ids, plugin["id"]]
            notes.append(f"已补充插件「{plugin.get('name') or ''}」")
        elif not plugin:
            notes.append("未找到匹配的表格 / 报表插件，将继续使用模型自身能力")

    if workflow_req:
        merged = {**cfg, **patch}
        patch["workflow"] = _build_workflow(db, merged)
        notes.append("已按最新能力重建工作流")

    if question_req:
        patch["suggest_enabled"] = True
        notes.append("已开启对话问题推荐")

    if new_prompt != prompt:
        patch["system_prompt"] = new_prompt

    if not patch:
        patch["system_prompt"] = f"{prompt.rstrip()}\n\n【补充要求】{text}".strip()
        notes.append("已将你的要求写入系统提示词")

    if notes:
        reply = "已理解你的指令：" + "；".join(notes) + "。配置已同步更新。"
    else:
        reply = "已理解你的指令，并同步更新了配置。"

    return {
        "reply": reply,
        "patch": patch,
        "notes": notes,
        "generated_by": "mock",
    }


def _conflict(
    conflict_id: str,
    severity: str,
    target: str,
    title: str,
    detail: str,
    suggestion: str,
    fix: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": conflict_id,
        "severity": severity,
        "target": target,
        "target_label": TARGET_LABELS.get(target, target),
        "title": title,
        "detail": detail,
        "suggestion": suggestion,
        "fix": fix,
    }


def detect_conflicts(db: Session, config: dict[str, Any]) -> dict[str, Any]:
    """审查完整配置，返回逻辑冲突与可执行修复补丁。

    TODO(LLM): 接入大模型时，把提示词、能力绑定与工作流打包为审查上下文，
    由模型输出同结构 JSON；本函数作为离线兜底。
    """
    cfg = dict(config)
    prompt = str(cfg.get("system_prompt") or "")
    kb_id = cfg.get("kb_dataset_id") or None
    kb_name = str(cfg.get("kb_dataset_name") or "").strip()
    plugin_ids = _as_list(cfg.get("plugin_ids"))
    datasets = _enabled_datasets(db)
    conflicts: list[dict[str, Any]] = []

    # 1) 提示词要求检索知识库，但没有绑定
    if _KNOWLEDGE_RE.search(prompt) and not kb_id:
        target = datasets[0] if datasets else None
        fix: dict[str, Any] = {}
        suggestion = "请先在知识库模块上传资料，再回到此处绑定"
        if target:
            fix = {
                "kb_dataset_id": target["id"],
                "kb_dataset_name": target.get("name") or "",
                "citation_enabled": True,
                "suggest_enabled": True,
            }
            suggestion = f"绑定知识库「{target.get('name') or ''}」并开启来源引用"
        conflicts.append(
            _conflict(
                "kb-required",
                "error",
                "kb",
                "提示词要求检索知识库，但未绑定知识库",
                "系统提示词中出现「知识库 / 文档检索」要求，当前配置没有绑定任何知识库，"
                "运行时将拿不到相关资料，回答容易失真。",
                suggestion,
                fix,
            )
        )

    # 2) 开启了来源引用，但没有知识库可引用
    if cfg.get("citation_enabled") and not kb_id:
        conflicts.append(
            _conflict(
                "citation-without-kb",
                "warning",
                "citation",
                "已开启来源引用，但缺少知识库",
                "来源引用依赖知识库检索结果，未绑定知识库时该开关不会产生任何引用。",
                "关闭来源引用，或先绑定知识库",
                {"citation_enabled": False},
            )
        )

    # 3) 提示词要求表格 / 报表能力，但未绑定对应插件
    if _TABLE_RE.search(prompt) and not any(
        _TABLE_PLUGIN_RE.search(
            f"{row.get('name') or ''} {row.get('description') or ''}"
        )
        for row in capability_catalog(db).get("plugins", [])
        if row.get("id") in plugin_ids
    ):
        plugin = _first_plugin(db, _TABLE_PLUGIN_RE)
        fix = {}
        suggestion = "请先在插件市场安装表格 / 报表处理插件"
        if plugin:
            fix = {"plugin_ids": [*plugin_ids, plugin["id"]]}
            suggestion = f"绑定插件「{plugin.get('name') or ''}」"
        conflicts.append(
            _conflict(
                "table-plugin-missing",
                "warning",
                "plugin",
                "提示词涉及表格 / 报表处理，但未绑定插件",
                "当前提示词要求处理 Excel、表格或报表数据，但没有挂载对应插件，"
                "智能体只能基于模型自身知识作答。",
                suggestion,
                fix,
            )
        )

    # 4) 已绑定知识库，但提示词完全没有使用知识库的约束
    if kb_id and prompt and not _KNOWLEDGE_IN_PROMPT_RE.search(prompt):
        conflicts.append(
            _conflict(
                "kb-not-used",
                "warning",
                "system_prompt",
                "已绑定知识库，但提示词未要求使用",
                "知识库已经接入，但系统提示词没有要求检索或引用，运行时可能不会访问知识库。",
                "在提示词中补充知识库检索与引用要求",
                {
                    "system_prompt": (
                        f"{prompt.rstrip()}\n\n【知识库使用】回答前优先检索知识库"
                        f"「{kb_name or '已绑定知识库'}」，并标注引用来源。"
                    ).strip()
                },
            )
        )

    # 5) 工作流为空
    if not _as_list(cfg.get("workflow")):
        conflicts.append(
            _conflict(
                "workflow-empty",
                "warning",
                "workflow",
                "工作流程为空",
                "智能体缺少可执行的工作流，复杂任务容易遗漏步骤或输出结构不稳定。",
                "按当前能力自动生成工作流",
                {"workflow": _build_workflow(db, cfg)},
            )
        )

    return {
        "conflicts": conflicts[:MAX_CONFLICTS],
        "checked_at": datetime.now(UTC).isoformat(),
        "generated_by": "mock",
    }


def sandbox_reply(
    db: Session, config: dict[str, Any], question: str = ""
) -> dict[str, Any]:
    """生成伴生沙箱的静默测试回复。

    TODO(LLM): 接入大模型时，用当前配置组装系统提示词并真实调用一次，
    将模型回复、耗时与 token 原样返回；本函数作为 Mock 兜底。
    """
    cfg = dict(config)
    name = str(cfg.get("name") or "智能体").strip()
    description = str(cfg.get("description") or "").strip()
    question = (question or "").strip() or "请用一句话说明你能提供的帮助和当前能力边界。"

    parts: list[str] = []
    intro = f"你好，我是「{name}」。"
    if description:
        intro += description
    parts.append(intro)

    capabilities: list[str] = []
    for group, ids_key, label in (
        ("mcp", "mcp_server_ids", "MCP 工具"),
        ("plugins", "plugin_ids", "插件"),
        ("skills", "skill_ids", "技能"),
    ):
        names = _catalog_names(db, group, _as_list(cfg.get(ids_key)))
        if names:
            capabilities.append(f"{label}：{'、'.join(names[:3])}")
    if capabilities:
        parts.append("当前已就绪的能力包括 " + "；".join(capabilities) + "。")

    kb_name = str(cfg.get("kb_dataset_name") or "").strip()
    if cfg.get("kb_dataset_id"):
        parts.append(
            f"知识库「{kb_name or '已绑定知识库'}」已接入，回答时会优先检索并标注来源。"
        )
    else:
        parts.append("当前未绑定知识库，涉及内部资料的问题我会明确说明无法查证。")

    if cfg.get("citation_enabled"):
        parts.append("输出会附带来源引用。")
    if cfg.get("suggest_enabled"):
        parts.append("对话开始时会给出推荐问题。")

    parts.append(f"针对测试问题「{question}」，我会先识别意图，再按工作流逐步处理，最后给出结论与依据。")

    reply = "\n".join(parts)
    return {
        "reply": reply,
        "latency_ms": 320,
        "tokens": len(reply),
        "model": "copilot-mock",
    }
