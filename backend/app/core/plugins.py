"""插件运行时。

插件是能力扩展包，按 Preset 生效：
- kind=prompt：system_prompt 追加到该 Preset 的系统消息，影响模型行为；
- kind=tool：声明式 HTTP 工具，注册进模型 tools，调用时按请求模板发出 HTTP 请求。

工具命名：plugin__<pluginKey>__<toolName>，与 MCP 的 mcp__server__tool 并列，
避免命名冲突并便于反解归属。
"""
from __future__ import annotations

import io
import json
import logging
import re
import time
import zipfile
from typing import TYPE_CHECKING, Any

from .builtin_plugins import PLATFORM_ONLY_CAPABILITIES
from .prompt_blocks import merge_prompt_blocks

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from ..models import Plugin

logger = logging.getLogger(__name__)

_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_.-]+)\}")
_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MAX_RESULT_CHARS = 4000


# ---------------------------------------------------------------- 归属解析
def tool_full_name(plugin_key: str, tool_name: str) -> str:
    return f"plugin__{plugin_key}__{tool_name}"


def parse_tool_full_name(full_name: str) -> tuple[str, str]:
    """plugin__<key>__<tool> -> (key, tool)。"""
    parts = full_name.split("__", 2)
    if len(parts) != 3 or parts[0] != "plugin":
        raise ValueError(f"非法插件工具名: {full_name}")
    return parts[1], parts[2]


# ---------------------------------------------------------------- Preset 过滤
def allowed_plugins(db: "Session", preset: Any) -> list["Plugin"]:
    """解析某 Preset 允许使用的插件。

    - preset 为空或 plugin_ids 为 NULL：继承全部已启用插件；但市场安装的
      人设类插件（source=cordis-market 且 kind=prompt）必须由 Preset 显式选择，
      否则它们自带的人设会盖过 Preset 自己的系统提示词（切换预设看起来没效果）
    - plugin_ids 为空列表：该 Preset 明确不启用任何插件
    """
    from ..models import Plugin

    plugins = db.query(Plugin).filter(Plugin.enabled.is_(True)).order_by(Plugin.installed_at).all()
    ids = getattr(preset, "plugin_ids", None) if preset is not None else None
    if ids is None:
        return [
            p
            for p in plugins
            if not (p.kind == "prompt" and p.source == "cordis-market")
        ]
    allow = set(ids)
    return [p for p in plugins if p.id in allow]


# ---------------------------------------------------------------- 内置工具装配
def _tool_spec_name(spec: dict[str, Any]) -> str:
    return str((spec.get("function") or {}).get("name") or "")


def _log_tool_assembly_diff(
    legacy: list[dict[str, Any]], assembled: list[dict[str, Any]]
) -> None:
    """dual 模式：比对「按插件装配」与「全量内置工具」的名称差异。"""
    legacy_names = {_tool_spec_name(spec) for spec in legacy} - {""}
    assembled_names = {_tool_spec_name(spec) for spec in assembled} - {""}
    missing = sorted(legacy_names - assembled_names)
    extra = sorted(assembled_names - legacy_names)
    if missing or extra:
        logger.warning(
            "内置工具插件化装配与全量结果存在差异：缺少 %s；多出 %s",
            missing,
            extra,
        )
    else:
        logger.info("内置工具插件化装配与全量结果一致（%d 个）", len(assembled_names))


def assemble_builtin_tool_specs(db: Session, preset: Any) -> tuple[dict[str, Any], ...] | None:
    """按 Preset 启用的插件装配内置工具规格。

    - off（默认）：返回 None，调用方沿用 ``all_builtin_specs()``，行为不变；
    - dual：与全量内置工具（含 ask_user）做快照比对并记录差异，仍返回 None；
    - on：返回装配结果（含 ask_user），由调用方直接作为内置工具清单。
    """
    from ..config import settings
    from .local_runtime import ASK_USER_TOOL_SPEC
    from .tool_registry import all_builtin_specs, specs_for_plugin_keys

    mode = (getattr(settings, "tool_plugin_gate", "off") or "off").strip().lower()
    if mode not in {"dual", "on"}:
        return None

    keys = {p.key for p in allowed_plugins(db, preset)}
    assembled = specs_for_plugin_keys(keys)
    if "dsh-ask-user" in keys:
        assembled.append(ASK_USER_TOOL_SPEC)

    if mode == "dual":
        _log_tool_assembly_diff([*all_builtin_specs(), ASK_USER_TOOL_SPEC], assembled)
        return None
    return tuple(assembled)


# ---------------------------------------------------------------- 注入内容构建
def build_prompt_fragment(plugins: list["Plugin"]) -> str:
    """把插件的指令片段合并为一段系统提示词扩展。"""
    return merge_prompt_blocks(
        [
            (f"【插件：{p.name}（{p.key} v{p.version}）】", p.system_prompt or "")
            for p in plugins
        ]
    )


def strip_plugin_prompt(fragment: str, plugin_key: str) -> str:
    """从插件提示词片段中移除某个插件的整块内容。

    块头格式为【插件：<名称>（<key> v<版本>）】；按块头切分后丢弃命中的块，
    用于按本轮开关撤下插件能力，避免「工具已撤下但指令还让模型去调用」。
    """
    if not fragment:
        return ""
    blocks = re.split(r"(?=【插件：)", fragment)
    kept = [
        block
        for block in blocks
        if not (
            block.startswith("【插件：")
            and f"（{plugin_key} v" in block.split("\n", 1)[0]
        )
    ]
    return "".join(kept).strip()


def build_tool_specs(plugins: list["Plugin"]) -> tuple[dict[str, Any], ...]:
    """把插件声明的工具转成 OpenAI tools 规格（已带 plugin__ 命名空间）。"""
    specs: list[dict[str, Any]] = []
    for p in plugins:
        for tool in p.tools or []:
            if not isinstance(tool, dict):
                continue
            # 平台内部能力只做进程内调用，不作为工具下发给模型
            if tool.get("capability") in PLATFORM_ONLY_CAPABILITIES:
                continue
            # 内置工具组插件（builtin_group）当前仍由 tool_registry 统一提供，
            # 装配切换前不注入 plugin__ 命名空间，避免与真实内置工具重复。
            if tool.get("builtin_group"):
                continue
            name = tool.get("name") if isinstance(tool, dict) else None
            if not name:
                continue
            full_name = tool_full_name(p.key, name)
            if not _TOOL_NAME_RE.match(full_name):
                continue
            params = tool.get("parameters") or {"type": "object", "properties": {}}
            specs.append(
                {
                    "type": "function",
                    "function": {
                        "name": full_name,
                        "description": tool.get("description") or f"{p.name}: {name}",
                        "parameters": params,
                    },
                }
            )
    return tuple(specs)


# ---------------------------------------------------------------- HTTP 工具执行
def _render(value: Any, args: dict[str, Any]) -> Any:
    """递归填充请求模板中的 {arg} 占位符。整串占位时保留原始类型。"""
    if isinstance(value, str):
        whole = _PLACEHOLDER_RE.fullmatch(value.strip())
        if whole:
            return args.get(whole.group(1), "")
        return _PLACEHOLDER_RE.sub(lambda m: str(args.get(m.group(1), "")), value)
    if isinstance(value, dict):
        return {k: _render(v, args) for k, v in value.items()}
    if isinstance(value, list):
        return [_render(v, args) for v in value]
    return value


async def execute_plugin_tool(
    plugin: "Plugin",
    tool_name: str,
    args: dict[str, Any],
    *,
    kb_dataset_id: str | None = None,
    kb_dataset_name: str | None = None,
    user_id: str = "",
) -> str:
    """执行插件声明的工具：capability 走进程内实现，其余按 request 模板发 HTTP。

    kb_dataset_id 来自当前 Preset 绑定的知识库：仅在本次调用内生效，
    未绑定的预设调用 kb_search 会被拒绝。
    user_id 为当前调用者身份：平台内置工具据此限制只能读取自己的数据。
    """
    spec = next(
        (t for t in (plugin.tools or []) if isinstance(t, dict) and t.get("name") == tool_name),
        None,
    )
    if spec is None:
        raise ValueError(f"插件 {plugin.key} 未声明工具: {tool_name}")

    # 平台内置插件：直接调用进程内能力注册表，不产生 HTTP 往返
    capability = str(spec.get("capability") or "")
    if capability:
        from .platform_capabilities import dispatch, kb_scope

        with kb_scope(kb_dataset_id, kb_dataset_name):
            return dispatch(capability, args, user_id=user_id)

    import httpx

    request = spec.get("request") or {}
    url = str(request.get("url") or "").strip()
    if not url:
        raise ValueError(f"插件工具 {tool_name} 缺少 request.url")
    method = str(request.get("method") or "GET").upper()
    headers = _render(request.get("headers") or {}, args)
    params = _render(request.get("params") or {}, args)
    body = _render(request.get("body"), args) if request.get("body") is not None else None
    timeout = float(request.get("timeout") or 20)

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        resp = await client.request(method, url, headers=headers, params=params, json=body)

    text = resp.text or ""
    if len(text) > _MAX_RESULT_CHARS:
        text = f"{text[:_MAX_RESULT_CHARS]}\n…（结果过长已截断，原文 {len(text)} 字符）"
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {text[:300]}")
    return text or f"(HTTP {resp.status_code}，空响应)"


# ---------------------------------------------------------------- 安装包解析
def parse_manifest(raw: bytes, filename: str) -> dict[str, Any]:
    """解析插件清单：支持 .json 清单文件与含 plugin.json 的 .zip 安装包。"""
    if filename.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith(".json")]
            target = next(
                (n for n in names if n.rsplit("/", 1)[-1].lower() in ("plugin.json", "manifest.json")),
                names[0] if names else None,
            )
            if target is None:
                raise ValueError("zip 安装包内未找到 plugin.json / manifest.json")
            raw = zf.read(target)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"插件清单不是合法 JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("插件清单必须是 JSON 对象")
    return data


def plugin_prompt_preview(plugin: "Plugin") -> str:
    fragment = build_prompt_fragment([plugin])
    return fragment.strip()


def elapsed_ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)
