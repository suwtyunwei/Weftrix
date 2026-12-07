"""平台内置能力注册表（兼容转发层）。

能力实现已按域迁移到 ``app/core/capabilities/providers/platform_*.py``，
并统一用 ``@capability(..., kind="platform")`` 注册。本模块只保留三件事：

1. ``CAPABILITIES`` 视图：由能力注册中心按 ``kind="platform"`` 生成的旧结构
   （``{id: {description, parameters, handler}}``），供内置插件与平台 MCP 复用；
2. ``dispatch()``：默认走注册中心；``AIOPS_CAPABILITY_COMPAT=1`` 时走旧字典路径；
3. 兼容再导出：``kb_search`` / ``kb_scope`` 等被其它模块直接导入的符号。

新增平台能力请只在 providers 目录增加模块，不要修改本文件。
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any

from .capabilities import all_specs, discover, get_optional
from .capabilities.providers.platform_kb import (
    kb_list_datasets,
    kb_scope,
    kb_search,
    kb_status,
    list_kb_documents,
    list_own_knowledge_bases,
)

_MAX_RESULT_CHARS = 12_000
_log = logging.getLogger(__name__)


def _compat_enabled() -> bool:
    """兼容开关：回退到由注册中心生成的旧字典查找路径。"""
    return os.environ.get("AIOPS_CAPABILITY_COMPAT", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _build_capabilities() -> dict[str, dict[str, Any]]:
    """把 kind=platform 的能力投影成旧版 CAPABILITIES 结构。"""
    discover()
    table: dict[str, dict[str, Any]] = {}
    for spec in all_specs():
        if spec.kind != "platform":
            continue
        table[spec.id] = {
            "description": str(spec.metadata.get("description") or spec.title),
            "parameters": spec.metadata.get("parameters")
            or {"type": "object", "properties": {}, "required": []},
            "handler": spec.provider,
        }
    if not table:
        _log.warning("平台能力注册表为空，请检查 providers/platform_*.py 是否可导入")
    return table


CAPABILITIES: dict[str, dict[str, Any]] = _build_capabilities()


def dispatch(name: str, args: dict[str, Any] | None, *, user_id: str = "") -> str:
    """执行一个平台能力并返回文本结果（供插件工具 / MCP 工具复用）。

    user_id 为调用者身份，会以内部参数 ``_user_id`` 注入，供会话/记忆类
    能力做数据隔离；调用方未提供身份时，相关工具将拒绝返回私有数据。
    """
    payload = dict(args or {})
    if user_id:
        payload.setdefault("_user_id", user_id)
    if _compat_enabled():
        entry = CAPABILITIES.get(name)
        if entry is None:
            raise ValueError(f"未知平台能力: {name}")
        result = entry["handler"](payload)
    else:
        spec = get_optional(name)
        if spec is None or spec.provider is None:
            raise ValueError(f"未知平台能力: {name}")
        result = spec.provider(payload)
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > _MAX_RESULT_CHARS:
        text = f"{text[:_MAX_RESULT_CHARS]}\n…（结果过长已截断，原文 {len(text)} 字符）"
    return text


__all__ = [
    "CAPABILITIES",
    "dispatch",
    "kb_list_datasets",
    "kb_scope",
    "kb_search",
    "kb_status",
    "list_kb_documents",
    "list_own_knowledge_bases",
]
