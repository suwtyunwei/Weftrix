"""智能体工厂：自然语言 → 结构化配置 → 落库为可运行的 Agent 预设 + 对外发布。

分工：LLM 只负责理解需求并输出结构化配置；本模块负责能力校验、名称去重、
凭据生成与持久化。模型不可用或输出无法解析时使用规则兜底，保证「一句话
创建智能体」始终可用。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import UploadFile
from sqlalchemy.orm import Session

from ..models import (
    AgentDeployment,
    KnowledgeBase,
    McpServer,
    ModelConfig,
    Plugin,
    Preset,
    Skill,
    ThirdPartyKnowledgeBase,
)
from .provider_hub import PROVIDERS

logger = logging.getLogger(__name__)

VALID_MODES = ("standard", "aiops", "creator", "plugin", "coding")

# 生成智能体时允许上传的参考资料限制
MAX_UPLOAD_FILES = 6
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
PER_FILE_CHARS = 12000
TOTAL_FILE_CHARS = 30000
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

DEFAULT_APPEARANCE: dict[str, Any] = {
    "assistant_name": "",
    "subtitle": "AI 智能助手",
    "welcome": "你好，我是你的专属智能助手，有什么可以帮你？",
    "theme_color": "#3b82f6",
    "avatar": "",
    "icon": "🤖",
    "position": "bottom-right",
    "width": 384,
    "height": 600,
}

# 运维场景常见系统/组件别名：用于规则兜底时匹配平台已有能力
_ALIASES: dict[str, tuple[str, ...]] = {
    "prometheus": ("prometheus", "普罗米修斯", "指标", "监控", "告警"),
    "grafana": ("grafana", "仪表盘", "看板", "可视化"),
    "skywalking": ("skywalking", "链路", "调用链", "追踪", "trace"),
    "elasticsearch": ("elasticsearch", "elastic", "日志", "elk", "检索"),
    "loki": ("loki", "日志"),
    "zabbix": ("zabbix", "告警", "监控"),
    "kubernetes": ("kubernetes", "k8s", "容器", "pod", "集群"),
    "docker": ("docker", "容器"),
    "mysql": ("mysql", "数据库"),
    "redis": ("redis", "缓存"),
    "nginx": ("nginx", "网关", "反向代理"),
    "shell": ("shell", "命令", "终端", "脚本"),
    "ssh": ("ssh", "远程登录", "远程主机"),
    "web": ("联网", "搜索", "网页", "检索"),
    "ragflow": ("ragflow", "rag flow", "知识库问答"),
    "office": ("word", "excel", "ppt", "文档", "报表", "表格"),
}

_NAME_PREFIXES = (
    "请帮我", "帮我", "请", "创建一个", "创建", "新建一个", "新建", "搭建一个", "搭建",
    "生成一个", "生成", "设计一个", "设计", "做一个", "做", "开发一个", "开发",
)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _short(text: str, limit: int) -> str:
    text = _clean(text)
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


# --------------------------------------------------------------------------- #
# 能力目录
# --------------------------------------------------------------------------- #
def capability_catalog(db: Session) -> dict[str, list[dict[str, Any]]]:
    """汇总平台可被智能体使用的能力：MCP / 插件 / 技能 / 知识库。"""
    mcp = [
        {
            "id": row.id,
            "name": row.name,
            "transport": row.transport,
            "description": _short(
                " ".join(
                    part
                    for part in (
                        row.transport,
                        row.command or "",
                        row.url or "",
                    )
                    if part
                ),
                80,
            ),
            "enabled": bool(row.enabled),
        }
        for row in db.query(McpServer).order_by(McpServer.created_at).all()
    ]
    plugins = [
        {
            "id": row.id,
            "name": row.name,
            "kind": row.kind,
            "description": _short(row.description or "", 80),
            "enabled": bool(row.enabled),
        }
        for row in db.query(Plugin).order_by(Plugin.installed_at).all()
    ]
    skills = [
        {
            "id": row.id,
            "name": row.name,
            "description": _short(row.description or "", 80),
            "enabled": bool(row.enabled),
        }
        for row in db.query(Skill).order_by(Skill.created_at).all()
    ]
    datasets: list[dict[str, Any]] = []
    for row in db.query(KnowledgeBase).order_by(KnowledgeBase.created_at).all():
        datasets.append(
            {
                "id": f"own:{row.id}",
                "name": row.name,
                "description": _short(row.description or "", 80),
                "enabled": bool(row.enabled),
            }
        )
    for row in db.query(ThirdPartyKnowledgeBase).order_by(
        ThirdPartyKnowledgeBase.created_at
    ).all():
        datasets.append(
            {
                "id": f"tp:{row.id}",
                "name": row.name or row.dataset_name or "第三方知识库",
                "description": _short(
                    f"{row.provider} · {row.dataset_name or row.dataset_id or ''}", 80
                ),
                "enabled": bool(row.enabled),
            }
        )
    return {"mcp": mcp, "plugins": plugins, "skills": skills, "datasets": datasets}


def _catalog_text(catalog: dict[str, list[dict[str, Any]]]) -> str:
    def render(title: str, rows: list[dict[str, Any]]) -> str:
        if not rows:
            return f"{title}：无"
        lines = [
            f"- id={row['id']} | 名称={row['name']} | 说明={row.get('description') or ''}"
            + ("" if row.get("enabled", True) else " | 已停用")
            for row in rows
        ]
        return f"{title}：\n" + "\n".join(lines)

    return "\n".join(
        (
            render("MCP 服务器", catalog["mcp"]),
            render("插件", catalog["plugins"]),
            render("技能", catalog["skills"]),
            render("知识库", catalog["datasets"]),
        )
    )


# --------------------------------------------------------------------------- #
# 生成
# --------------------------------------------------------------------------- #
_GEN_PROMPT = """你是 Weftrix 智能体平台的配置专家。请根据用户需求，从平台已有能力中挑选组件，生成一个可直接运行的智能体配置。

{capabilities}

生成要求：
1. name：简短的中文名称（不超过 20 个汉字），直接体现用途；
2. description：一句话说明适用场景（不超过 60 字）；
3. system_prompt：中文系统提示词（300~600 字），写清角色定位、目标、可调用工具的使用方式、执行步骤与输出要求；
4. mcp_server_ids / plugin_ids / skill_ids：只能从上面列出的 id 中选择，没有合适的就留空数组；
5. kb_dataset_id：需要知识检索且存在匹配的知识库时才填写，否则填 null；
6. mode：从 standard / aiops / coding / creator / plugin 中选择最贴近的一个；
7. workflow：3~6 条执行步骤（字符串数组），说明拿到需求后如何用工具完成；
8. tool_plan：数组，每项 {{"name": "能力名称", "type": "mcp|plugin|skill|kb", "usage": "在该场景中的用途"}}；
9. suggest_enabled：是否开启对话问题推荐（有知识库时建议 true）；
10. citation_enabled：有知识库时是否要求回答标注来源；
11. mcp_services：仅当用户在需求中明确给出 MCP 服务地址（和令牌）时填写，从原话中提取，
    不要编造；没有就输出空数组。每项 {{"name": "简短名称", "url": "http(s)://...", "token": "原样令牌"}}。

输出要求：直接输出精简的 JSON 本体（可解析、不要注释、不要在 JSON 前后写任何文字），
system_prompt 控制在 500 字内，workflow 3~5 条，tool_plan 不超过 6 条。

只输出一个 JSON 对象，不要输出解释或 Markdown 代码块。JSON 结构：
{{"name": "", "description": "", "system_prompt": "", "mode": "standard",
  "mcp_server_ids": [], "plugin_ids": [], "skill_ids": [], "kb_dataset_id": null,
  "mcp_services": [],
  "suggest_enabled": true, "citation_enabled": true,
  "workflow": [], "tool_plan": [], "summary": ""}}

用户需求：{prompt}"""


def _default_model(db: Session) -> ModelConfig | None:
    row = (
        db.query(ModelConfig)
        .filter(ModelConfig.is_active.is_(True))
        .order_by(ModelConfig.created_at.desc())
        .first()
    )
    return row or db.query(ModelConfig).order_by(ModelConfig.created_at).first()


def _endpoint(cfg: ModelConfig) -> tuple[str, str, str]:
    base = (cfg.base_url or "").strip().rstrip("/")
    if not base:
        meta = PROVIDERS.get(cfg.provider) or {}
        base = str(meta.get("base_url") or "").rstrip("/")
    return base, (cfg.api_key or "").strip(), cfg.model


def _parse_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


async def _request_config(db: Session, prompt: str) -> dict[str, Any]:
    cfg = _default_model(db)
    if cfg is None:
        return {}
    base, key, model = _endpoint(cfg)
    if not base or not key:
        return {}
    catalog = capability_catalog(db)
    body = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": _GEN_PROMPT.format(
                    capabilities=_catalog_text(catalog), prompt=prompt
                ),
            }
        ],
        "temperature": 0.3,
        "max_tokens": 8192,
        "stream": False,
    }
    try:
        async with httpx.AsyncClient(timeout=280.0) as client:
            # 生成配置属于结构化输出任务，不需要长思考；
            # 对 Qwen3 等思考模型显式关闭可显著提速（20s → 数秒）。
            # 若服务端不识别该字段返回 4xx，则自动回退到原始请求。
            resp = await client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={**body, "enable_thinking": False},
            )
            if resp.status_code in (400, 422):
                resp = await client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json=body,
                )
        if resp.status_code >= 400:
            logger.warning("[agent] 生成失败 HTTP %s", resp.status_code)
            return {}
        message = (resp.json().get("choices") or [{}])[0].get("message") or {}
        content = str(message.get("content") or "")
        reasoning = str(
            message.get("reasoning_content") or message.get("reasoning") or ""
        )
        data = _parse_json(content) or _parse_json(reasoning)
        if not data:
            logger.warning(
                "[agent] 模型输出无法解析 content=%d reasoning=%d",
                len(content),
                len(reasoning),
            )
        return data
    except Exception as exc:  # noqa: BLE001 - 生成失败走规则兜底
        logger.warning("[agent] 生成异常 %s: %s", type(exc).__name__, exc)
        return {}


def _fallback_name(prompt: str) -> str:
    text = _clean(prompt)
    for prefix in _NAME_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    text = re.split(r"[，。,.;；:：\n]", text, maxsplit=1)[0].strip()
    text = re.sub(r"^(一个|一款|一名)", "", text).strip()
    return _short(text or "专属智能体", 20)


def _tokens(prompt: str) -> set[str]:
    lowered = prompt.lower()
    hits: set[str] = set()
    for key, aliases in _ALIASES.items():
        if key in lowered or any(alias in lowered for alias in aliases):
            hits.add(key)
    return hits


def _match_ids(
    rows: list[dict[str, Any]], tokens: set[str]
) -> list[str]:
    """按别名命中资源名称/说明，返回匹配的 id（仅启用的资源）。"""
    matched: list[str] = []
    for row in rows:
        if not row.get("enabled", True):
            continue
        text = f"{row.get('name') or ''} {row.get('description') or ''}".lower()
        if any(token in text for token in tokens):
            matched.append(row["id"])
    return matched


def _fallback_config(
    db: Session, prompt: str, catalog: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    tokens = _tokens(prompt)
    name = _fallback_name(prompt)
    mcp_ids = _match_ids(catalog["mcp"], tokens)
    plugin_ids = _match_ids(catalog["plugins"], tokens)
    skill_ids = _match_ids(catalog["skills"], tokens)
    dataset_ids = _match_ids(catalog["datasets"], tokens)
    kb_id = dataset_ids[0] if dataset_ids else None
    kb_name = ""
    if kb_id:
        kb_name = next(
            (row["name"] for row in catalog["datasets"] if row["id"] == kb_id), ""
        )
    mode = "aiops" if {"prometheus", "grafana", "skywalking", "zabbix", "loki"} & tokens else "standard"

    tool_lines: list[str] = []
    for group, label in (
        (mcp_ids, "MCP"),
        (plugin_ids, "插件"),
        (skill_ids, "技能"),
    ):
        for rid in group:
            row = next(
                (
                    item
                    for key in ("mcp", "plugins", "skills")
                    for item in catalog[key]
                    if item["id"] == rid
                ),
                None,
            )
            if row:
                tool_lines.append(f"- {label}「{row['name']}」：{row.get('description') or ''}")

    system_prompt = (
        f"你是「{name}」，一名专业的{'运维（SRE）' if mode == 'aiops' else 'AI'}助手。\n"
        f"用户需求：{_clean(prompt)}\n\n"
        "工作原则：\n"
        "1. 先明确目标与已知信息，必要时调用工具获取实时数据，不要凭空猜测；\n"
        "2. 结论先行，给出判断依据（指标 / 日志 / 链路等证据），再给出可执行建议；\n"
        "3. 涉及多个数据源时交叉验证，冲突时说明差异与可能原因；\n"
        "4. 回答使用中文，结构清晰，避免冗长。"
    )
    if tool_lines:
        system_prompt += "\n\n可用能力：\n" + "\n".join(tool_lines)
    if kb_name:
        system_prompt += f"\n\n知识检索：优先使用知识库「{kb_name}」检索标准流程与历史案例。"

    workflow = [
        "理解用户问题，确认目标、时间范围与影响范围",
        "调用可用工具采集指标、日志或链路数据",
        "交叉分析数据，定位根因或给出结论",
        "输出结论与可执行的处置建议",
    ]
    tool_plan = [
        {"name": row["name"], "type": "mcp", "usage": "采集实时数据"}
        for row in catalog["mcp"]
        if row["id"] in mcp_ids
    ]
    tool_plan += [
        {"name": row["name"], "type": "plugin", "usage": "扩展分析与处理能力"}
        for row in catalog["plugins"]
        if row["id"] in plugin_ids
    ]
    tool_plan += [
        {"name": row["name"], "type": "skill", "usage": "按标准流程执行"}
        for row in catalog["skills"]
        if row["id"] in skill_ids
    ]
    if kb_name:
        tool_plan.append({"name": kb_name, "type": "kb", "usage": "检索标准流程与历史案例"})

    return {
        "name": name,
        "description": _short(_clean(prompt), 60),
        "system_prompt": system_prompt,
        "mode": mode,
        "mcp_server_ids": mcp_ids,
        "plugin_ids": plugin_ids,
        "skill_ids": skill_ids,
        "kb_dataset_id": kb_id,
        "kb_dataset_name": kb_name,
        "suggest_enabled": bool(kb_id),
        "citation_enabled": bool(kb_id),
        "workflow": workflow,
        "tool_plan": tool_plan,
        "summary": "已根据需求匹配平台能力并生成配置",
    }


def _validate_config(
    db: Session, raw: dict[str, Any], prompt: str
) -> tuple[dict[str, Any], list[str]]:
    """校验模型输出：能力 id 必须真实存在且启用，缺失字段用规则值补齐。"""
    catalog = capability_catalog(db)
    fallback = _fallback_config(db, prompt, catalog)
    warnings: list[str] = []

    valid = {
        "mcp": {row["id"]: row for row in catalog["mcp"]},
        "plugins": {row["id"]: row for row in catalog["plugins"]},
        "skills": {row["id"]: row for row in catalog["skills"]},
        "datasets": {row["id"]: row for row in catalog["datasets"]},
    }

    def pick_ids(key: str, source: str) -> list[str]:
        value = raw.get(key)
        if value is None:
            return list(fallback.get(key) or [])
        if not isinstance(value, list):
            warnings.append(f"{key} 格式不正确，已忽略")
            return list(fallback.get(key) or [])
        chosen: list[str] = []
        for item in value:
            item = str(item)
            row = valid[source].get(item)
            if row is None:
                warnings.append(f"未找到能力 {item}，已自动忽略")
                continue
            if not row.get("enabled", True):
                warnings.append(f"能力「{row['name']}」已停用，已自动忽略")
                continue
            chosen.append(item)
        return chosen

    kb_id = raw.get("kb_dataset_id")
    if kb_id:
        kb_id = str(kb_id)
        row = valid["datasets"].get(kb_id)
        if row is None or not row.get("enabled", True):
            warnings.append("所选知识库不存在或已停用，已自动忽略")
            kb_id = fallback.get("kb_dataset_id")
    else:
        kb_id = fallback.get("kb_dataset_id")
    kb_name = next(
        (row["name"] for row in catalog["datasets"] if row["id"] == kb_id), ""
    )

    mode = str(raw.get("mode") or fallback.get("mode") or "standard")
    if mode not in VALID_MODES:
        warnings.append(f"模式 {mode} 不支持，已回退为 standard")
        mode = "standard"

    name = _clean(str(raw.get("name") or "")) or fallback["name"]
    name = _short(name, 20)
    description = _short(str(raw.get("description") or fallback["description"]), 120)
    system_prompt = str(raw.get("system_prompt") or "").strip() or fallback["system_prompt"]

    workflow = raw.get("workflow")
    if not isinstance(workflow, list) or not workflow:
        workflow = fallback["workflow"]
    workflow = [str(item) for item in workflow][:8]

    tool_plan = raw.get("tool_plan")
    if not isinstance(tool_plan, list):
        tool_plan = fallback["tool_plan"]

    mcp_ids = pick_ids("mcp_server_ids", "mcp")
    plugin_ids = pick_ids("plugin_ids", "plugins")
    skill_ids = pick_ids("skill_ids", "skills")

    return (
        {
            "name": name,
            "description": description,
            "system_prompt": system_prompt,
            "mode": mode,
            "mcp_server_ids": mcp_ids,
            "plugin_ids": plugin_ids,
            "skill_ids": skill_ids,
            "kb_dataset_id": kb_id,
            "kb_dataset_name": kb_name,
            "suggest_enabled": bool(
                raw.get("suggest_enabled", fallback["suggest_enabled"])
            ),
            "citation_enabled": bool(
                raw.get("citation_enabled", fallback["citation_enabled"])
            ),
            "workflow": workflow,
            "tool_plan": tool_plan,
            "summary": str(raw.get("summary") or fallback["summary"]),
        },
        warnings,
    )


async def _mcp_http_diagnostic(server: McpServer) -> str:
    """MCP SDK 报错较笼统时，补一次 HTTP 握手探测，给出状态码与响应摘要。"""
    if not server.url:
        return ""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "weftrix", "version": "1.0"},
        },
    }
    headers = dict(server.headers or {})
    headers.update(
        {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
    )
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(server.url, headers=headers, json=payload)
        if resp.status_code >= 400:
            detail = " ".join((resp.text or "").split())[:120]
            return f"HTTP {resp.status_code} {detail}".strip()
    except Exception as exc:  # noqa: BLE001 - 诊断失败时退回原始异常
        return f"{type(exc).__name__}: {str(exc)[:100]}"
    return ""


async def ensure_platform_mcp(
    db: Session, name: str | None, url: str, token: str
) -> tuple[str, str, list[str]]:
    """把外部 MCP 服务登记到平台 MCP 客户端，并返回 (id, name, 提示)。

    同一地址重复提交时复用原记录，只更新令牌；这样智能体工坊可以直接
    「配置并接入整个平台」，不需要先去设置页手动添加 MCP。
    """
    url = url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("MCP 地址需为 http(s)://host/path 格式")

    row = db.query(McpServer).filter(McpServer.url == url).first()
    warnings: list[str] = []
    if row is None:
        base = (name or "").strip() or f"mcp-{parsed.hostname.replace('.', '-')}"
        base = re.sub(r"[^A-Za-z0-9_-]", "-", base).strip("-")[:28] or "mcp-server"
        candidate = base
        index = 2
        while db.query(McpServer).filter(McpServer.name == candidate).first():
            candidate = f"{base}-{index}"
            index += 1
        row = McpServer(
            name=candidate,
            transport="streamable-http",
            url=url,
            headers={},
            enabled=True,
            fail_on_startup_error=False,
        )
        db.add(row)
        db.flush()
        warnings.append(f"已添加 MCP 服务「{row.name}」到平台 MCP 客户端")
    else:
        warnings.append(f"已复用平台已有的 MCP 服务「{row.name}」")
        row.enabled = True
        row.transport = "streamable-http"

    if token.strip():
        headers = dict(row.headers or {})
        headers["Authorization"] = f"Bearer {token.strip()}"
        row.headers = headers
    db.commit()
    db.refresh(row)

    # 重新生成 dsh patch，下一次运行即可热加载
    try:
        from .mcp_registry import write_patches

        write_patches(db.query(McpServer).order_by(McpServer.created_at).all())
    except Exception:  # noqa: BLE001 - patch 失败不阻断配置生成
        logger.exception("[agent] 写入 MCP patch 失败")

    try:
        from .mcp_registry import list_server_tools

        tools = await asyncio.wait_for(list_server_tools(row), timeout=12)
        warnings.append(f"MCP 连通正常，发现 {len(tools)} 个工具")
    except Exception as exc:  # noqa: BLE001 - 连通性失败只提示，不阻断创建
        diagnostic = await _mcp_http_diagnostic(row)
        detail = diagnostic or str(exc)
        warnings.append(
            f"MCP 连通性检测失败：{detail}（智能体仍会绑定，请检查地址或令牌）"
        )
    return row.id, row.name, warnings


_MCP_URL_RE = re.compile(r"https?://[^\s，。；、）)\"'<>]+", re.I)
_MCP_TOKEN_RE = re.compile(
    r"(?:token|令牌|密钥|api[_-]?key)\s*(?:为|是|[:：=])\s*([A-Za-z0-9_\-.]{6,})",
    re.I,
)


def _extract_mcp_services(raw: dict[str, Any], prompt: str) -> list[dict[str, str]]:
    """从模型结果或用户原话中提取 MCP 地址与令牌。

    只接受在用户原话里真实出现过的地址/令牌，避免模型编造外部端点。
    """
    services: list[dict[str, str]] = []
    items = raw.get("mcp_services") if isinstance(raw, dict) else None
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip().rstrip(".,;，。；、)")
            if not re.match(r"^https?://", url, re.I):
                continue
            if url.lower() not in prompt.lower():
                continue
            token = str(item.get("token") or "").strip()
            if token and token not in prompt:
                token = ""
            services.append(
                {
                    "name": str(item.get("name") or "").strip()[:32],
                    "url": url,
                    "token": token[:512],
                }
            )
    if services:
        return services[:3]

    # 模型未给出结构化字段时的兜底：从原话里的 URL / token 描述提取
    urls = [
        item.rstrip(".,;，。；、)")
        for item in _MCP_URL_RE.findall(prompt)
        if item.rstrip(".,;，。；、)")
    ]
    if not urls:
        return []
    mcp_urls = [item for item in urls if "mcp" in item.lower()]
    url = (mcp_urls or urls)[0]
    match = _MCP_TOKEN_RE.search(prompt)
    return [{"name": "", "url": url, "token": (match.group(1) if match else "")[:512]}]


async def generate_agent_config(
    db: Session,
    prompt: str,
    forced_mcp_ids: list[str] | None = None,
    forced_model_id: str | None = None,
    forced_plugin_ids: list[str] | None = None,
    forced_skill_ids: list[str] | None = None,
    forced_kb_id: str | None = None,
) -> dict[str, Any]:
    """自然语言 → 结构化配置（含校验警告与生成来源）。"""
    raw = await _request_config(db, prompt)
    if raw:
        config, warnings = _validate_config(db, raw, prompt)
        config["generated_by"] = "model"
    else:
        catalog = capability_catalog(db)
        config = _fallback_config(db, prompt, catalog)
        config, warnings = _validate_config(db, config, prompt)
        config["generated_by"] = "rules"
        warnings.insert(0, "模型未返回可用配置，已按需求关键词匹配平台能力生成")
    # 一句话里可能直接带了 MCP 地址与令牌：自动登记到平台 MCP 客户端并绑定
    auto_ids: list[str] = []
    auto_names: list[str] = []
    notes: list[str] = []
    for service in _extract_mcp_services(raw or {}, prompt):
        try:
            mcp_id, mcp_name, mcp_notes = await ensure_platform_mcp(
                db, service["name"], service["url"], service["token"]
            )
        except Exception as exc:  # noqa: BLE001 - 单个服务失败不影响生成
            notes.append(f"MCP 接入失败：{str(exc)[:140]}")
            continue
        if mcp_id not in auto_ids:
            auto_ids.append(mcp_id)
            auto_names.append(mcp_name)
        notes.extend(mcp_notes)
    if auto_names:
        notes.insert(0, "已从一句话需求中识别并接入 MCP：" + "、".join(auto_names))
    warnings = notes + warnings

    forced_mcp_ids = list(dict.fromkeys(auto_ids + list(forced_mcp_ids or [])))
    if forced_mcp_ids:
        current = [
            item for item in config.get("mcp_server_ids", []) if item not in forced_mcp_ids
        ]
        config["mcp_server_ids"] = list(forced_mcp_ids) + current
    # 能力智能预判：用户确认的插件 / 技能 / 知识库优先绑定到生成结果
    if forced_plugin_ids:
        current = [
            item
            for item in config.get("plugin_ids", [])
            if item not in forced_plugin_ids
        ]
        config["plugin_ids"] = list(dict.fromkeys([*forced_plugin_ids, *current]))
        warnings.append("已按能力预判绑定插件")
    if forced_skill_ids:
        current = [
            item
            for item in config.get("skill_ids", [])
            if item not in forced_skill_ids
        ]
        config["skill_ids"] = list(dict.fromkeys([*forced_skill_ids, *current]))
        warnings.append("已按能力预判绑定技能")
    if forced_kb_id:
        catalog = capability_catalog(db)
        hit = next(
            (item for item in catalog["datasets"] if item["id"] == forced_kb_id),
            None,
        )
        if hit:
            config["kb_dataset_id"] = forced_kb_id
            config["kb_dataset_name"] = hit.get("name")
            warnings.append(f"已按能力预判绑定知识库：{hit.get('name')}")
        else:
            warnings.append("预选知识库不存在，已忽略")
    # 运行模型由用户在工坊显式选择；未选择时跟随平台默认模型
    config["model_config_id"] = None
    if forced_model_id:
        if db.get(ModelConfig, forced_model_id) is None:
            warnings.append("所选模型不存在，已改为跟随平台默认模型")
        else:
            config["model_config_id"] = forced_model_id
    return {"config": config, "warnings": warnings}


async def generate_agent_config_from_uploads(
    db: Session,
    prompt: str,
    files: list[UploadFile],
    forced_mcp_ids: list[str] | None = None,
    forced_mcp_names: list[str] | None = None,
    forced_model_id: str | None = None,
    forced_plugin_ids: list[str] | None = None,
    forced_skill_ids: list[str] | None = None,
    forced_kb_id: str | None = None,
) -> dict[str, Any]:
    """读取上传的文档/图片，把内容并入需求后生成配置。

    PDF / Word / Excel / PPT / 文本统一走知识库同款解析器抽取文本；
    图片当前作为参考附件登记（模型支持识图时可扩展为多模态输入）。
    """
    if not files:
        raise ValueError("请至少上传一个文件")
    if len(files) > MAX_UPLOAD_FILES:
        raise ValueError(f"最多上传 {MAX_UPLOAD_FILES} 个文件")

    parsed: list[tuple[str, str, bool]] = []
    images: list[str] = []
    skipped: list[str] = []
    for upload in files:
        name = Path(upload.filename or "附件").name
        raw = await upload.read()
        if not raw:
            skipped.append(f"{name}（空文件）")
            continue
        if len(raw) > MAX_UPLOAD_BYTES:
            skipped.append(f"{name}（超过 20MB）")
            continue
        if Path(name).suffix.lower() in IMAGE_SUFFIXES:
            images.append(name)
            continue
        try:
            from .own_kb import extract_text

            text = extract_text(name, raw)
        except Exception as exc:  # noqa: BLE001 - 单个文件失败不影响其余文件
            skipped.append(f"{name}（{exc}）")
            continue
        text = (text or "").strip()
        if not text:
            skipped.append(f"{name}（未提取到文本，可能是扫描件）")
            continue
        parsed.append((name, text[:PER_FILE_CHARS], len(text) > PER_FILE_CHARS))

    if not parsed and not images:
        detail = "；".join(skipped) or "文件内容为空"
        raise ValueError(f"未能从附件中提取到可用内容：{detail}")

    requirement = prompt.strip() or "请根据附件内容创建一个可用的智能体"
    sections = [f"用户需求：{requirement}"]
    if parsed:
        chunks: list[str] = []
        budget = TOTAL_FILE_CHARS
        for name, text, truncated in parsed:
            chunk = text[:budget]
            budget -= len(chunk)
            suffix = "（内容过长已截断）" if truncated or len(chunk) < len(text) else ""
            chunks.append(f"--- 附件：{name} ---\n{chunk}{suffix}")
            if budget <= 0:
                break
        sections.append("参考资料：\n" + "\n\n".join(chunks))
    if images:
        sections.append(
            "参考图片：" + "、".join(images) + "（请结合文件名与用户需求理解图片用途）"
        )
    if forced_mcp_names:
        sections.append(
            "平台已接入 MCP 服务："
            + "、".join(forced_mcp_names)
            + "，请将其作为核心数据源并在配置中绑定。"
        )

    result = await generate_agent_config(
        db,
        "\n\n".join(sections),
        forced_mcp_ids=forced_mcp_ids,
        forced_model_id=forced_model_id,
        forced_plugin_ids=forced_plugin_ids,
        forced_skill_ids=forced_skill_ids,
        forced_kb_id=forced_kb_id,
    )
    warnings = list(result.get("warnings") or [])
    if parsed:
        warnings.insert(0, "已解析附件：" + "、".join(name for name, _, _ in parsed))
    if images:
        warnings.insert(0, "已接收图片：" + "、".join(images))
    if skipped:
        warnings.insert(0, "部分附件未使用：" + "；".join(skipped))
    result["warnings"] = warnings
    return result


# --------------------------------------------------------------------------- #
# 创建 / 更新
# --------------------------------------------------------------------------- #
def _unique_preset_name(db: Session, name: str) -> str:
    base = _short(name, 20) or "智能体"
    candidate = base
    index = 2
    while db.query(Preset).filter(Preset.name == candidate).first():
        candidate = f"{base} · {index}"
        index += 1
    return candidate


def _unique_agent_id(db: Session) -> str:
    while True:
        value = f"agent_{uuid.uuid4().hex[:10]}"
        if not db.query(AgentDeployment).filter(
            AgentDeployment.agent_id == value
        ).first():
            return value


def create_agent(
    db: Session, config: dict[str, Any], username: str
) -> tuple[Preset, AgentDeployment]:
    """把生成配置保存为 Agent 预设，并创建对外发布记录。"""
    name = _unique_preset_name(db, str(config.get("name") or "智能体"))
    mode = str(config.get("mode") or "standard")
    if mode not in VALID_MODES:
        mode = "standard"
    preset = Preset(
        name=name,
        description=str(config.get("description") or "")[:256],
        system_prompt=str(config.get("system_prompt") or ""),
        mode=mode,
        mcp_server_ids=list(config.get("mcp_server_ids") or []),
        plugin_ids=list(config.get("plugin_ids") or []),
        skill_ids=list(config.get("skill_ids") or []),
        kb_dataset_id=config.get("kb_dataset_id") or None,
        kb_dataset_name=config.get("kb_dataset_name") or None,
        suggest_enabled=bool(config.get("suggest_enabled")),
        citation_enabled=bool(config.get("citation_enabled", True)),
        # 工坊生成的预设：在预设页标记来源，且不在聊天预设下拉框中展示
        origin="studio",
        model_config_id=(
            str(config["model_config_id"])
            if config.get("model_config_id")
            and db.get(ModelConfig, str(config["model_config_id"])) is not None
            else None
        ),
    )
    db.add(preset)
    db.flush()
    appearance = dict(DEFAULT_APPEARANCE)
    appearance["assistant_name"] = name
    deployment = AgentDeployment(
        agent_id=_unique_agent_id(db),
        preset_id=preset.id,
        name=name,
        description=str(config.get("description") or "")[:512],
        created_by=username,
        enabled=True,
        api_key=f"wxk_{secrets.token_hex(20)}",
        widget_token=f"wwd_{secrets.token_hex(20)}",
        appearance=appearance,
        allowed_origins=[],
    )
    db.add(deployment)
    db.commit()
    db.refresh(preset)
    db.refresh(deployment)
    return preset, deployment


def apply_preset_config(db: Session, preset: Preset, config: dict[str, Any]) -> None:
    """更新智能体底层预设（名称除外：名称由发布记录统一维护）。"""
    for field in ("description", "system_prompt"):
        if field in config and config[field] is not None:
            setattr(preset, field, str(config[field]))
    if config.get("mode") in VALID_MODES:
        preset.mode = config["mode"]
    for field in ("mcp_server_ids", "plugin_ids", "skill_ids"):
        if field in config and isinstance(config[field], list):
            setattr(preset, field, [str(item) for item in config[field]])
    if "kb_dataset_id" in config:
        kb_id = config.get("kb_dataset_id") or None
        preset.kb_dataset_id = kb_id
        name = config.get("kb_dataset_name")
        if kb_id and not name:
            # 只传 id 时补齐知识库名称，避免前端展示为空白
            prefix, _, raw_id = kb_id.partition(":")
            if prefix == "own":
                row = db.get(KnowledgeBase, raw_id)
                name = row.name if row else ""
            elif prefix == "tp":
                row = db.get(ThirdPartyKnowledgeBase, raw_id)
                name = (row.name or row.dataset_name) if row else ""
        preset.kb_dataset_name = name or None
    for field in ("suggest_enabled", "citation_enabled"):
        if field in config and config[field] is not None:
            setattr(preset, field, bool(config[field]))
    if "model_config_id" in config:
        model_id = config.get("model_config_id") or None
        preset.model_config_id = (
            str(model_id)
            if model_id and db.get(ModelConfig, str(model_id)) is not None
            else None
        )
