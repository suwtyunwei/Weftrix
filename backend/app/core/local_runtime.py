"""本地 dsh 运行时（LocalHarnessRuntime）。

在 deepseek-harness-sdk 不可用时提供与其语义一致的本地实现：
- 内容块数组输入（text / image）
- 轨迹事件流（turn/start → message/delta* → tool/* → turn/end）
- MCP 工具桥：提示词中出现 `mcp__<server>__<tool>` 时真实调用已配置的
  streamable-http MCP 服务器（闭环验证平台 MCP Server）
- RunResult 结构与官方 SDK 对齐
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

from .dsh_runtime import ContentBlock, EventCallback, RunResult, RuntimeContext
from .office_tools import OFFICE_TOOL_SPECS, execute_office_tool
from .user_ask import create_ask, wait_for_answer
from .workspace_tools import FS_TOOL_SPECS, execute_fs_tool, workspace_display
from .ssh_tools import SSH_TOOL_SPECS, execute_ssh_tool
from .shell_tools import SHELL_TOOL_SPECS, execute_shell_tool
from .tool_registry import access_deny_reason, all_builtin_specs, execute_builtin, resolve_tool

# 向用户弹窗提问的内置工具：缺少必要参数（如文件名、保存路径）时由模型调用
ASK_USER_TOOL_SPEC: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "ask_user",
        "description": (
            "当完成任务所必需的信息缺失时（例如用户只说「新建一个文件」但没说文件名 / 路径、"
            "要求保存但没说保存位置、操作对象不明确），调用本工具向用户弹窗提问并等待回答。"
            "禁止自行猜测关键参数，必须先提问。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "向用户提出的问题，简洁明确"},
                "title": {"type": "string", "description": "弹窗标题，如「新建文件」"},
                "placeholder": {"type": "string", "description": "输入框提示文字，如 report.md"},
                "suggestions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "可选候选值，供用户一键选择（最多 6 个）",
                },
            },
            "required": ["question"],
        },
    },
}

# 匹配提示词中的工具调用指令: mcp__server__tool / plugin__key__tool {"arg": ...}
# 工具名与参数之间用任意空白分隔；参数用非贪婪 ``{.*?}`` 匹配，避免 DOTALL 下
# 贪婪匹配把第一个调用之后的正文（含后续工具调用）全部吞进参数。参数内可能含
# 嵌套花括号，实际提取由 _extract_tool_args 做括号配平处理，正则只负责定位起点。
_TOOL_CALL_RE = re.compile(
    r"((?:mcp|plugin)__[A-Za-z0-9_-]+__[A-Za-z0-9_-]+)(?:\s*(\{))?", re.DOTALL
)


def _extract_tool_args(text: str, open_idx: int) -> str:
    """从 ``open_idx`` 指向的 ``{`` 起做花括号配平，返回完整参数 JSON 字符串。

    正则无法可靠处理含嵌套对象/数组的 JSON 参数，这里逐字符扫描并跟踪括号深度，
    遇 ``}`` 使深度归零即截断；未闭合时返回到末尾的剩余文本（交由 json 解析报错）。
    """
    depth = 0
    in_string = False
    escape = False
    for i in range(open_idx, len(text)):
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx : i + 1]
    return text[open_idx:]


def parse_tool_call_text(text: str) -> list[tuple[str, str | None]]:
    """从提示词文本中解析出全部工具调用，返回 ``[(工具全名, 参数JSON 或 None), ...]``。

    逐个匹配工具名，命中 ``{`` 时按括号配平提取参数，保证同一提示词中出现多个
    工具调用时不会被前一个的参数吞掉后续内容。
    """
    calls: list[tuple[str, str | None]] = []
    for m in _TOOL_CALL_RE.finditer(text or ""):
        if m.group(2) is None:
            calls.append((m.group(1), None))
        else:
            calls.append((m.group(1), _extract_tool_args(text, m.start(2))))
    return calls
# OpenAI function calling 对工具名的约束
_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# 一次对话中最多允许的「模型 → 工具 → 模型」往返轮数
_MAX_TOOL_ROUNDS = 4

# 统一注入到系统消息的排版规范：让助手输出结构化、美观的 Markdown
_FORMAT_GUIDE = (
    "\n\n【输出格式要求（必须遵守）】\n"
    "1. 结构：结论先行；内容较多时用「## 小标题」分段，每段不超过 3 行，禁止大段连续文字。\n"
    "2. 列表：并列要点、步骤、命令、参数一律用 Markdown 列表（- 或 1.），不要用逗号堆在一段里。\n"
    "3. 表格：涉及两个及以上对象的对比、状态汇总、指标数据、配置项、处置建议时，必须使用 "
    "Markdown 表格；表头必须加粗，且表格第二行必须写分隔行，例如："
    "`| **项目** | **状态** | **建议** |` 换行 `| --- | --- | --- |`。\n"
    "4. 强调：关键结论、风险与数值用 **加粗**；术语、命令用 `行内代码`；长代码用标注语言的围栏代码块。\n"
    "5. 展开：列表项较长时用「**加粗前缀**：说明」的形式，提升可读性。\n"
    "6. 语气：中文、专业、简洁，避免空话与重复；末尾用列表给出可执行的下一步。"
)
# 回灌给模型的单次工具结果上限（Prometheus 查询结果可能极大，避免超出上下文窗口）
_MAX_TOOL_RESULT_CHARS = 4000

# 权限预设：只读拦截所有写/执行类工具；工作区内修改拦截高危工具；完全访问不限制
_ACCESS_MODE_LABELS = {"readonly": "只读", "workspace": "工作区内修改", "full": "完全访问"}
_ACCESS_MODE_PROMPTS = {
    "readonly": (
        "只能调用查询类工具；写操作与执行类工具会被系统拦截，禁止臆造执行结果。"
        "如果用户要求新建 / 修改 / 删除文件，必须明确告知「当前为只读模式，没有权限」，"
        "并提示可在输入框下方切换到「工作区内修改」。"
    ),
    "workspace": "允许常规查询与修改；删除、执行命令、重启等高危工具会被系统拦截。",
    "full": "可调用全部已启用工具，执行前需自行评估风险。",
}
# 部分推理服务未开启 tool parser，Qwen 会把工具调用以原生文本输出：
# <tool_call><function=xxx><parameter=k>v</parameter></function></tool_call>
_INLINE_TOOL_OPEN = "<tool_call>"
_INLINE_TOOL_CLOSE = "</tool_call>"
_INLINE_FUNC_RE = re.compile(r"<function=([^>\s]+)>\s*(.*?)\s*</function>", re.DOTALL)
_INLINE_PARAM_RE = re.compile(r"<parameter=([^>]+)>\s*(.*?)\s*</parameter>", re.DOTALL)

_inline_call_seq = 0


def _coerce_arg(raw: str) -> Any:
    text = raw.strip()
    if not text:
        return ""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _parse_tool_arguments(raw: Any) -> tuple[dict[str, Any], str]:
    """解析模型给出的工具参数，返回 ``(参数, 错误说明)``。

    小参数 / 量化模型以及输出被「最大输出 Token」截断时，常会给出
    残缺 JSON（例如只输出到 ``{"file_path": "xxx"`` 就结束）。这类参数
    若原样回灌到消息历史，部分 OpenAI 兼容网关会直接以
    ``MALFORMED_RESPONSE`` 拒绝整轮请求，因此调用方必须先用本函数
    净化，再决定是否执行工具。
    """
    text = raw if isinstance(raw, str) else json.dumps(raw or {}, ensure_ascii=False)
    text = text.strip()
    if not text:
        return {}, ""
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        return {}, f"{exc.msg}（第 {exc.lineno} 行第 {exc.colno} 列）"
    if not isinstance(value, dict):
        return {}, "工具参数必须是 JSON 对象"
    return value, ""


def parse_inline_tool_call(block: str) -> dict[str, Any] | None:
    """把 Qwen 原生 <tool_call> 文本解析成 OpenAI tool_call 结构。"""
    global _inline_call_seq
    text = block.strip()
    name = ""
    args: dict[str, Any] = {}

    # 兼容 JSON 形式：{"name": "...", "arguments": {...}}
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            name = str(data.get("name") or data.get("function") or "")
            raw_args = data.get("arguments") or data.get("parameters") or {}
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args) if raw_args.strip() else {}
                except json.JSONDecodeError:
                    raw_args = {}
            args = raw_args if isinstance(raw_args, dict) else {}
    else:
        m = _INLINE_FUNC_RE.search(text)
        if m:
            name = m.group(1)
            body = m.group(2)
            params = _INLINE_PARAM_RE.findall(body)
            if params:
                args = {k.strip(): _coerce_arg(v) for k, v in params}
            elif body.strip().startswith("{"):
                # 兼容 <function=x>{"k": v}</function> 混合写法
                try:
                    data = json.loads(body)
                    if isinstance(data, dict):
                        args = data
                except json.JSONDecodeError:
                    pass

    if not name:
        return None
    _inline_call_seq += 1
    return {
        "id": f"inline_{_inline_call_seq}",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
    }


class _InlineToolFilter:
    """流式剥离正文中的 <tool_call> 文本。

    feed 返回本次新增的可展示文本（不负责推送，由调用方决定去处）；
    opened 在首次遇到 <tool_call> 时置 True，供调用方在"过程叙述 →
    工具调用"切换时收回已展示的叙述（message/reset）。
    """

    def __init__(self) -> None:
        self._buf = ""
        self._in_tool = False
        self.opened = False
        self.calls: list[dict[str, Any]] = []

    def feed(self, delta: str) -> str:
        self._buf += delta
        visible: list[str] = []
        while True:
            if not self._in_tool:
                idx = self._buf.find(_INLINE_TOOL_OPEN)
                if idx == -1:
                    keep = self._partial_prefix()
                    chunk = self._buf[: len(self._buf) - keep]
                    self._buf = self._buf[len(self._buf) - keep :]
                    if chunk:
                        visible.append(chunk)
                    return "".join(visible)
                if idx > 0:
                    visible.append(self._buf[:idx])
                self._buf = self._buf[idx + len(_INLINE_TOOL_OPEN) :]
                self._in_tool = True
                self.opened = True
            else:
                end = self._buf.find(_INLINE_TOOL_CLOSE)
                if end == -1:
                    return "".join(visible)
                block = self._buf[:end]
                self._buf = self._buf[end + len(_INLINE_TOOL_CLOSE) :]
                self._in_tool = False
                call = parse_inline_tool_call(block)
                if call:
                    self.calls.append(call)

    def flush(self) -> str:
        """流结束时返回残留的普通文本；未闭合的工具标记直接丢弃。"""
        rest = ""
        if not self._in_tool and self._buf:
            rest = self._buf
        self._buf = ""
        return rest

    def _partial_prefix(self) -> int:
        """缓冲区末尾可能是 <tool_call> 的前缀时先扣住，避免半截标签漏出。"""
        for k in range(min(len(self._buf), len(_INLINE_TOOL_OPEN) - 1), 0, -1):
            if self._buf.endswith(_INLINE_TOOL_OPEN[:k]):
                return k
        return 0


class LocalHarnessRuntime:
    """本地模拟 dsh agent：确定性输出 + 真实 MCP 工具桥接。"""

    def __init__(self, context: RuntimeContext):
        self.context = context
        # 当前 run 的事件回调（ask_user 提问时需要向前端推送 user/ask 事件）
        self._emit: EventCallback | None = None

    async def run(
        self,
        session_id: str,
        blocks: list[ContentBlock],
        on_event: EventCallback | None = None,
    ) -> RunResult:
        events: list[dict[str, Any]] = []
        notifications: list[dict[str, Any]] = []

        def emit(event_type: str, payload: dict[str, Any]) -> None:
            record = {"type": event_type, "session_id": session_id, **payload}
            events.append({"type": event_type, **payload})
            notifications.append(record)
            if on_event:
                on_event(event_type, payload)

        mp = self.context.model_params
        emit("turn/start", {"provider": mp.provider, "model": mp.model})
        # 记录当前会话：内置文件工具按会话隔离工作区目录
        self._session_id = session_id
        self._emit = emit

        text, images, files = _split_blocks(blocks)

        # 1) 工具调用桥：识别 mcp__ / plugin__ 指令并真实调用（Chat 模式禁用，保证只读）
        tool_results: list[str] = []
        chat_mode = (getattr(self.context, "mode", "agent") or "agent").lower() == "chat"
        for full_name, raw_args in ([] if chat_mode else parse_tool_call_text(text or "")):
            # 白名单校验：提示词里手写工具调用可绕过模型侧 tools 约束，
            # 执行前必须确认该工具属于当前 Preset 允许的工具集，否则拒绝。
            if not self._is_tool_allowed(full_name):
                deny_msg = f"工具 {full_name} 不在当前 Preset 的工具白名单内，已拒绝执行。"
                logger.warning("本地运行时拒绝越权工具调用: %s", full_name)
                emit("tool/call", {"tool": full_name, "arguments": {}, "denied": True})
                emit("tool/result", {"tool": full_name, "is_error": True, "content": deny_msg})
                tool_results.append(f"[TOOL] {full_name} {deny_msg}")
                continue
            try:
                args = json.loads(raw_args) if raw_args else {}
            except json.JSONDecodeError:
                args = {}
            emit("tool/call", {"tool": full_name, "arguments": args})
            try:
                result_text = await self._execute_tool(full_name, args, emit)
                emit("tool/result", {"tool": full_name, "is_error": False, "content": result_text})
                tool_results.append(f"[TOOL] {full_name} → {result_text}")
            except Exception as exc:  # 调用失败必须显性失败，不伪造成功
                emit("tool/result", {"tool": full_name, "is_error": True, "content": str(exc)})
                tool_results.append(f"[TOOL] {full_name} 调用失败: {exc}")

        # 2) 回复生成：配置了真实模型端点则走 OpenAI 兼容流式调用，否则本地回显
        images_out: list[dict[str, Any]] = []
        if mp.base_url and mp.api_key:
            final_response, finish, reasoning, images_out = await self._llm_reply(
                text, images, files, tool_results, emit
            )
        else:
            reasoning = ""
            if self.context.thinking:
                reasoning = self._emit_local_reasoning(text, images, files, tool_results, emit)
            summary = self._summarize(text, images, files)
            await self._stream_text(summary, emit)
            final_response = "\n".join([summary, *tool_results])
            finish = "completed"
            if mp.max_tokens and len(final_response) > mp.max_tokens * 4:  # 粗略 token 估算
                final_response = final_response[: mp.max_tokens * 4]
                finish = "max-tokens"

        emit("turn/end", {"kind": finish})
        return RunResult(
            session_id=session_id,
            final_response=final_response,
            final_images=images_out,
            reasoning=reasoning,
            finish_reason=finish,
            events=events,
            notifications=notifications,
        )

    def _emit_local_reasoning(
        self,
        text: str,
        images: list[ContentBlock],
        files: list[ContentBlock],
        tool_results: list[str],
        emit: EventCallback,
    ) -> str:
        """本地模式：输出真实的执行步骤（非伪造模型思维），供推理面板展示。"""
        mp = self.context.model_params
        steps = [
            f"1. 加载模型配置：{mp.provider}/{mp.model}",
            f"2. 应用 Preset：{self.context.system_prompt[:60] or '(未配置)'}",
            f"3. 解析输入：文本 {len(text)} 字，图片 {len(images)} 张，附件 {len(files)} 个",
        ]
        if tool_results:
            steps.append(f"4. MCP 工具调用：{len(tool_results)} 次")
        steps.append(f"{len(steps) + 1}. 未配置模型端点，使用本地运行时生成回复")
        reasoning = "\n".join(steps)
        for line in steps:
            emit("message/reasoning/delta", {"text": line + "\n"})
        return reasoning

    async def _execute_tool(
        self, full_name: str, args: dict[str, Any], emit: EventCallback | None = None
    ) -> str:
        """统一分发：注册表内置工具 → plugin__ 插件 → mcp__ MCP 协议 → ask_user 提问。"""
        # ask_user 是唯一不走注册机制的内置工具（需要 emit 回调）
        if full_name == "ask_user":
            return await self._ask_user(args, emit or self._emit)

        # 注册表可识别的内置工具（fs__ / office__ / ssh__ / shell__）
        if resolve_tool(full_name) is not None:
            denied = self._deny_reason(full_name)
            if denied:
                raise PermissionError(denied)
            return await execute_builtin(
                full_name, args,
                access_mode=self.context.access_mode or "workspace",
                session_id=self._session_id,
                workspace_dir=self.context.workspace_dir,
                web_search=bool(self.context.web_search),
            )

        # 声明式插件（plugin__xxx__yyy）
        if full_name.startswith("plugin__"):
            return await self._call_plugin_tool(full_name, args)

        # MCP 协议工具（mcp__server__tool）
        server, tool = _split_full_tool_name(full_name)
        return await self._call_tool(server, tool, args)

    async def _ask_user(self, args: dict[str, Any], emit: EventCallback | None) -> str:
        """向前端推送提问卡片并等待用户回答，返回值作为工具结果回灌模型。"""
        question = str(args.get("question") or "").strip()
        if not question:
            raise ValueError("ask_user 缺少 question 参数")
        raw = args.get("suggestions")
        suggestions = (
            [str(s).strip() for s in raw if str(s).strip()][:6] if isinstance(raw, list) else []
        )
        ask_id, _future = create_ask()
        payload = {
            "ask_id": ask_id,
            "question": question,
            "title": str(args.get("title") or "").strip(),
            "placeholder": str(args.get("placeholder") or "").strip(),
            "suggestions": suggestions,
        }
        if emit:
            emit("user/ask", payload)
        answer = await wait_for_answer(ask_id)
        if answer is None:
            if emit:
                emit("user/ask/timeout", {"ask_id": ask_id})
            return "用户未在规定时间内回答该问题。请先说明还缺哪些信息，不要猜测。"
        if not answer.strip():
            if emit:
                emit("user/ask/answered", {"ask_id": ask_id, "answer": ""})
            return "用户跳过了该问题（未提供信息）。请不要猜测，直接说明需要用户补充哪些信息。"
        if emit:
            emit("user/ask/answered", {"ask_id": ask_id, "answer": answer})
        return f"用户回答：{answer.strip()}"

    def _deny_reason(self, full_name: str) -> str | None:
        """按权限预设校验工具名：命中写/高危关键词则拒绝执行。"""
        return access_deny_reason(full_name, self.context.access_mode or "workspace")

    async def _call_plugin_tool(self, full_name: str, args: dict[str, Any]) -> str:
        """调用 Preset 启用的插件工具（声明式 HTTP 请求）。"""
        from .plugins import execute_plugin_tool, parse_tool_full_name

        key, tool_name = parse_tool_full_name(full_name)
        if full_name not in {
            spec["function"]["name"] for spec in self.context.plugin_tools
        }:
            raise RuntimeError(f"插件未在当前 Preset 启用: {key}")
        if self.context.session_factory is None:
            raise RuntimeError("运行时缺少 session_factory，无法调用插件工具")

        from ..models import Plugin

        with self.context.session_factory() as db:
            plugin = db.query(Plugin).filter(Plugin.key == key, Plugin.enabled.is_(True)).first()
            if plugin is None:
                raise RuntimeError(f"插件不存在或未启用: {key}")
            return await execute_plugin_tool(
                plugin,
                tool_name,
                args,
                kb_dataset_id=self.context.kb_dataset_id,
                kb_dataset_name=self.context.kb_dataset_name,
            )

    async def _call_tool(self, server: str, tool: str, args: dict[str, Any]) -> str:
        """调用 MCP 工具；服务器必须在该 Preset 的白名单内。"""
        if server not in self.context.mcp_server_names:
            raise RuntimeError(f"MCP 服务器未在当前 Preset 启用: {server}")
        if self.context.session_factory is None:
            raise RuntimeError("运行时缺少 session_factory，无法调用 MCP 工具")
        from .mcp_registry import call_mcp_tool

        with self.context.session_factory() as db:
            result = await call_mcp_tool(db, server, tool, args)
        if len(result) > _MAX_TOOL_RESULT_CHARS:
            return f"{result[:_MAX_TOOL_RESULT_CHARS]}\n…（结果过长已截断，原文 {len(result)} 字符）"
        return result

    def _is_tool_allowed(self, full_name: str) -> bool:
        """校验工具是否在当前 Preset 允许的工具白名单内。

        白名单由三部分构成：内置工具（builtin_tool_specs，为 None 时沿用全量内置 +
        ask_user）、插件声明式工具（plugin_tools）、Preset 启用的 MCP 工具全名。
        提示词中出现 ``mcp__``/``plugin__`` 指令即可绕过模型侧的 tools 约束调用任意
        工具，因此在执行前必须按白名单校验，防止越权调用未启用的内置工具。
        """
        if full_name == "ask_user":
            return True
        # 内置工具（fs__ / office__ / ssh__ / shell__）
        if resolve_tool(full_name) is not None:
            if self.context.builtin_tool_specs is not None:
                allowed = {
                    spec["function"]["name"]
                    for spec in self.context.builtin_tool_specs
                    if isinstance(spec, dict) and "function" in spec
                }
                if full_name not in allowed:
                    return False
            return True
        # 插件声明式工具
        if full_name.startswith("plugin__"):
            return full_name in {
                spec["function"]["name"] for spec in self.context.plugin_tools
            }
        # MCP 工具：服务器在白名单内即视为允许（具体工具在 _call_tool 里校验存在性）
        if full_name.startswith("mcp__"):
            try:
                server, _tool = _split_full_tool_name(full_name)
            except ValueError:
                return False
            return server in self.context.mcp_server_names
        return False

    async def _openai_tools(self) -> list[dict[str, Any]]:
        """注册表内置工具 + Preset 白名单内 MCP 工具 + 插件声明式工具，转成 OpenAI tools 参数。"""
        assembled = self.context.builtin_tool_specs
        builtin: list[dict[str, Any]] = (
            list(assembled)
            if assembled is not None
            else [*all_builtin_specs(), ASK_USER_TOOL_SPEC]
        )
        result: list[dict[str, Any]] = [
            *builtin,                      # 内置工具（插件化装配开启时按 Preset 筛选）
            *[spec for spec in self.context.plugin_tools if _TOOL_NAME_RE.match(spec["function"]["name"])],
        ]
        names = list(self.context.mcp_server_names)
        if not names or self.context.session_factory is None:
            return result
        from .mcp_registry import list_tools_for_servers

        with self.context.session_factory() as db:
            tools, _errors = await list_tools_for_servers(db, names)

        for t in tools:
            full_name = t["full_name"]
            if not _TOOL_NAME_RE.match(full_name):
                continue
            result.append(
                {
                    "type": "function",
                    "function": {
                        "name": full_name,
                        "description": t.get("description") or t.get("name") or full_name,
                        "parameters": t.get("input_schema")
                        or {"type": "object", "properties": {}},
                    },
                }
            )
        return result

    def _chat_history_messages(self, limit: int = 12, max_chars: int = 3000) -> list[dict[str, str]]:
        """Chat 模式走本地运行时（无工具、无会话进程），需自行拼最近对话保证多轮上下文。"""
        from ..database import SessionLocal
        from ..models import Message

        session_id = getattr(self, "_session_id", "")
        if not session_id:
            return []
        with SessionLocal() as db:
            rows = (
                db.query(Message)
                .filter(Message.session_id == session_id)
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(limit * 2)
                .all()
            )
        # 跳过「当前这一条用户消息」：它是本轮刚落库、即将由调用方作为 user 消息
        # 单独拼入，若再进历史会与当前提问重复。不能假设最新消息一定是用户消息——
        # team 模式 skip_user_message=True 时，落库顺序可能把助手消息排在用户消息之后，
        # 此时若按「最新一条是否 user」判断，会误把助手消息一并跳过。这里从最新的一端
        # 起找到第一条 user 消息（即当前提问）排除，其余历史（含助手消息）全部保留。
        sample: list[Any] = []
        skip_user = True
        for row in rows:
            if skip_user and row.role == "user":
                skip_user = False  # 排除当前这条用户消息，后续不再跳过
                continue
            sample.append(row)
        history: list[dict[str, str]] = []
        used = 0
        for row in sample:
            blocks = row.content_blocks or []
            if any(
                isinstance(b, dict) and b.get("type") in ("mode_suggestion", "ask", "error")
                for b in blocks
            ):
                continue
            text = "\n".join(
                str(b.get("text") or "")
                for b in blocks
                if isinstance(b, dict) and b.get("type") == "text"
            ).strip()
            if not text:
                continue
            used += len(text)
            if used > max_chars:
                break
            history.append({"role": "user" if row.role == "user" else "assistant", "content": text[:max_chars]})
            if len(history) >= limit:
                break
        return list(reversed(history))

    async def _llm_reply(
        self,
        text: str,
        images: list[ContentBlock],
        files: list[ContentBlock],
        tool_results: list[str],
        emit: EventCallback,
    ) -> tuple[str, str, str, list[dict[str, Any]]]:
        """OpenAI 兼容流式对话 + MCP 工具调用循环。

        返回 (正文, 结束原因, 推理过程, 图片输出列表)。
        - 有可用 MCP 工具时下发 tools，模型可自主调用；工具结果回灌后继续生成；
        - Qwen3 等 thinking 模型：vLLM 需 chat_template_kwargs.enable_thinking 才输出
          reasoning_content；推理增量以 message/reasoning/delta 事件推送；
        - 图片生成模型（名称含 image）：流式无文本输出时自动走非流式，
          从 response.choices[0].message.content 结构化数组中抽取 image_url 块。
        """
        import httpx

        mp = self.context.model_params
        user_parts = [text] if text else []
        user_parts += [f"[附件] {f.get('name')}: {f.get('path')}" for f in files]
        if tool_results:
            user_parts.append("工具调用结果：\n" + "\n".join(tool_results))

        # 图片按 OpenAI 兼容的多模态内容块下发给模型（data URI），
        # 仅文本占位会导致模型「看不到」图片、只能回答无法识别。
        image_parts = [
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{img.get('mimeType') or img.get('mime_type') or 'image/png'};"
                    f"base64,{img.get('data', '')}"
                },
            }
            for img in images
            if img.get("data")
        ]
        if image_parts:
            user_content: str | list[dict[str, Any]] = [
                {"type": "text", "text": "\n".join(user_parts) or "请分析下面的图片。"},
                *image_parts,
            ]
        else:
            user_content = "\n".join(user_parts)

        messages: list[dict[str, Any]] = []
        # 统一注入排版规范，保证助手输出结构美观（Preset 提示词只定义角色，不管排版）；
        # plugin_prompt 为该 Preset 启用插件贡献的能力指令
        mode = (self.context.access_mode or "workspace").lower()
        chat_mode = (getattr(self.context, "mode", "agent") or "agent").lower() == "chat"
        if chat_mode:
            # Chat 模式：纯对话，不注入工具/工作区规则，也不下发任何工具
            from .chat_mode_guard import CHAT_MODE_RULES

            mode_rules = CHAT_MODE_RULES
            extra_prompt = ""
        else:
            mode_rules = (
                f"\n\n【权限预设】当前为「{_ACCESS_MODE_LABELS.get(mode, mode)}」："
                + _ACCESS_MODE_PROMPTS.get(mode, _ACCESS_MODE_PROMPTS["workspace"])
                + "\n\n【工作区】当前会话工作区是用户项目根目录。"
                "可用内置工具操作文件：fs__list_files / fs__read_file / fs__write_file / fs__mkdir / fs__delete_file，"
                "path 参数一律使用相对工作区根目录的路径（例如 'backend/app/main.py'、'data/output.xlsx'），"
                "不要写绝对路径。"
                "用户要求新建文件、保存内容或整理目录时，必须调用对应工具真实落盘，禁止只口头声称已完成；"
                "工具返回权限不足（无权限）时，如实告知用户并提示切换权限预设，不得伪造执行结果。"
                "\n\n【Office 文档】用户要求生成 / 修改 Word（.docx）、Excel（.xlsx）、PPT（.pptx）时，必须调用对应工具："
                "office__create_word / office__modify_word / office__create_excel / office__modify_excel / office__create_ppt，"
                "真实生成二进制文件。"
                "严禁用 HTML 页面、Markdown 文件或纯文本冒充 Word / Excel / PPT；"
                "用户说「PPT / 演示文稿 / 幻灯片 / slides」时必须用 office__create_ppt 生成 .pptx，"
                "不得以「环境不支持」为由改用 HTML。"
                "生成前可用 office__read_document 查看已有文档内容（支持 docx / xlsx / pptx）；"
                "工具返回结果中包含下载链接，最终回复必须原样附上该链接（Markdown 链接格式）方便用户点击下载和在线预览。"
                "\n\n【远程主机】用户给出主机地址、用户名、密码（或密钥）、端口，并要求登录查看状态、排查问题、"
                "查询磁盘/内存/进程/日志等时，必须调用 ssh__exec 真实执行，不得只说「无法执行」或让用户自己去敲命令。"
                "一次只执行一条命令，拿到结果后可继续执行下一条；只能转述工具返回的真实输出，"
                "禁止编造命令结果；执行失败时如实说明错误原因（认证失败 / 网络不可达 / 命令被权限预设拦截）。"
                "回复中不要重复明文密码。"
                "\n\n【本地 Shell】在平台运行机器上执行命令，调用 shell__exec。"
                "场景包括：网络探测（curl -I URL / ping / nslookup / tracert）、版本查询（python/node --version）、"
                "进程检查（ps / tasklist）、Git 状态、系统资源、Docker/Kubectl 状态、端口连通性（Test-NetConnection / netstat）等。"
                "Windows 下优先用 PowerShell（Invoke-WebRequest 等价于 curl，Test-NetConnection 测端口），"
                "类 Unix 用 bash。用户说「帮我 curl 一下 baidu.com / 检查端口 8080 通不通 / 本机跑了几个进程」时，"
                "必须调用 shell__exec，不得回复「没有工具」或让用户自己敲命令。"
                "\n\n【信息缺失必须先提问】当完成任务所必需的信息缺失时，必须先调用 ask_user 工具向用户提问并等待回答，"
                "禁止自行猜测关键参数。典型场景：用户只说「新建一个文件」但没有文件名 / 路径、要求保存但没说保存到哪、"
                "操作对象或范围不明确。提问要具体，可给出建议值（suggestions）；拿到回答后再继续执行任务。"
            )
            extra_prompt = self.context.plugin_prompt
        system_content = (
            (self.context.system_prompt or "你是一个乐于助人的智能助手。")
            + extra_prompt
            + _FORMAT_GUIDE
            + mode_rules
        )
        messages.append({"role": "system", "content": system_content})
        if chat_mode:
            messages.extend(self._chat_history_messages())
        messages.append({"role": "user", "content": user_content})

        # Chat 模式不下发任何工具（含内置文件/Office/MCP/插件工具）
        tools = [] if chat_mode else await self._openai_tools()
        known_names = {t["function"]["name"] for t in tools}
        # 部分模型会把工具名写成裸名（range_query），这里映射回带命名空间的全名
        bare_names: dict[str, str] = {}
        for full in known_names:
            try:
                short = full.split("__", 2)[2]
            except IndexError:
                continue
            bare_names.setdefault(short, full)
        url = f"{(mp.base_url or '').rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {mp.api_key}"}

        # ---- DashScope 图片生成模型特判 ----
        # qwen-image-* 不支持 compatible-mode 的 chat/completions，必须走
        # /api/v1/services/aigc/multimodal-generation/generation（一次性请求）
        if mp.provider == "dashscope" and "image" in (mp.model or "").lower():
            try:
                return await self._dashscope_image_generate(
                    mp.base_url or "", headers, text, mp.model, emit
                )
            except Exception as exc:
                emit("error", {"message": f"DashScope 图片生成失败: {exc!r}"})
                return "", "error", "", []

        texts: list[str] = []
        reasonings: list[str] = []
        finish = "completed"
        used_tools = False
        # 最多 _MAX_TOOL_ROUNDS 轮工具 + 1 轮强制收尾，确保一定有面向用户的最终回答
        for round_idx in range(_MAX_TOOL_ROUNDS + 1):
            if self.context.cancel_event and self.context.cancel_event.is_set():
                emit("message/reset", {})
                emit("turn/end", {"kind": "interrupted"})
                finish = "interrupted"
                break
            final_round = round_idx == _MAX_TOOL_ROUNDS
            # 轨迹页按「模型请求轮次」展示，每轮单独记一个事件
            emit("turn/round", {"round": round_idx + 1, "final": final_round, "model": mp.model})
            if final_round:
                # 强制收尾轮：明确告知模型不再调用工具，直接输出最终回答。
                # 注意：vLLM 要求 system 消息只能在开头，这里必须用 user 角色追加。
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "（系统提示）以上工具调用结果已经足够，请直接输出面向用户的最终回答，"
                            "不要再调用任何工具。必须用 Markdown 组织：结论先行，使用小标题分段；"
                            "并列内容用列表；涉及多项对比/状态/指标时使用表格，且表头加粗；"
                            "关键信息加粗，保证排版美观、层次清晰。"
                        ),
                    }
                )
            payload: dict[str, Any] = {"model": mp.model, "messages": messages, "stream": True}
            if mp.max_tokens:
                payload["max_tokens"] = mp.max_tokens
            if self.context.thinking and "qwen3" in mp.model.lower():
                payload["chat_template_kwargs"] = {"enable_thinking": True}
            if tools:
                payload["tools"] = tools
                payload["tool_choice"] = "none" if final_round else "auto"

            content, reasoning, calls = "", "", []
            finish = "completed"
            last_exc: Exception | None = None
            for attempt in range(2):
                try:
                    content, reasoning, calls, finish = await self._stream_once(
                        url, headers, payload, emit, live=final_round
                    )
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    # HTTP 4xx 属确定性失败，重试无意义；其余（断连/5xx）重试一次
                    if attempt == 0 and not str(exc).lstrip().startswith("HTTP 4"):
                        emit("message/reset", {})
                        await asyncio.sleep(1.5)
            if last_exc is not None:
                emit("error", {"message": f"LLM 请求失败: {last_exc!r}"})
                # 错误明细由 run_manager 落库为常驻错误卡片，这里不再拼进正文
                return "".join(texts), "error", "".join(reasonings), []

            if reasoning:
                reasonings.append(reasoning)

            if not calls:
                # 本轮即最终回答（直接回答，或强制收尾成功）
                if content.strip():
                    texts.append(content.lstrip("\n"))
                    break
                # 可见文本为空：模型仍试图以文本形式调用工具被剥离，交给下一轮/恢复逻辑
                if final_round:
                    break
                continue

            # 本轮带工具调用：过程叙述只进思考卡片，不进最终正文
            used_tools = True
            if content.strip():
                reasonings.append(content)

            # 校正工具名（裸名 -> mcp__server__tool），保证回灌的 tool_calls 合法
            for call in calls:
                fn = call["function"]
                name = fn["name"]
                if name not in known_names and name in bare_names:
                    fn["name"] = bare_names[name]

            # 参数净化：残缺 / 非法 JSON 不能原样回灌。
            # 网关（自定义 OpenAI 兼容服务）会用 JSON.parse 校验历史 tool_calls，
            # 收到残缺参数就返回 MALFORMED_RESPONSE 中断整轮；这里统一改为合法
            # 空对象占位，并把真实错误通过 tool 消息回传给模型自行纠正。
            parsed_calls: list[tuple[dict[str, Any], dict[str, Any], str]] = []
            for call in calls:
                fn = call["function"]
                args, arg_error = _parse_tool_arguments(fn.get("arguments"))
                fn["arguments"] = "{}" if arg_error else json.dumps(args, ensure_ascii=False)
                parsed_calls.append((call, args, arg_error))

            # 模型请求工具：回灌 assistant tool_calls + tool 结果，再继续一轮
            messages.append(
                {"role": "assistant", "content": content or "", "tool_calls": calls}
            )
            for call, args, arg_error in parsed_calls:
                full_name = call["function"]["name"]
                if arg_error:
                    result_text = (
                        f"工具参数不是合法的 JSON（{arg_error}），本次未执行。"
                        "请重新输出完整、合法的 JSON 参数；内容较长时可先写入简短版本再追加。"
                    )
                    emit(
                        "tool/call",
                        {"tool": full_name, "arguments": args, "invalid_arguments": True},
                    )
                    emit(
                        "tool/result",
                        {"tool": full_name, "is_error": True, "content": result_text},
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id") or full_name,
                            "content": result_text,
                        }
                    )
                    continue
                emit("tool/call", {"tool": full_name, "arguments": args})
                try:
                    result_text = await self._execute_tool(full_name, args, emit)
                    emit("tool/result", {"tool": full_name, "is_error": False, "content": result_text})
                except Exception as exc:  # 工具失败显性回传模型，不伪造成功
                    result_text = f"调用失败: {exc}"
                    emit("tool/result", {"tool": full_name, "is_error": True, "content": str(exc)})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id") or full_name,
                        "content": result_text,
                    }
                )

        # 兜底恢复：工具轮耗尽且强制收尾仍无输出时，再明确要求一次总结
        if not "".join(texts).strip():
            if used_tools:
                messages.append(
                    {
                        "role": "user",
                        "content": "（系统提示）请立即基于以上工具调用结果输出最终回答，禁止调用工具；"
                        "用 Markdown 排版（小标题 + 列表 + 表格，表头加粗），确保层次清晰。",
                    }
                )
                payload = {"model": mp.model, "messages": messages, "stream": True}
                if mp.max_tokens:
                    payload["max_tokens"] = mp.max_tokens
                if self.context.thinking and "qwen3" in mp.model.lower():
                    payload["chat_template_kwargs"] = {"enable_thinking": True}
                emit(
                    "turn/round",
                    {"round": _MAX_TOOL_ROUNDS + 2, "final": True, "model": mp.model},
                )
                try:
                    content, reasoning, _calls, finish = await self._stream_once(
                        url, headers, payload, emit, live=True
                    )
                    if reasoning:
                        reasonings.append(reasoning)
                    if content.strip():
                        texts.append(content.lstrip("\n"))
                except Exception as exc:
                    emit("error", {"message": f"LLM 请求失败: {exc}"})
            if not "".join(texts).strip():
                texts.append("（模型未能生成最终回答：工具调用已达上限。请重试或换个问法。）")
        # 图片生成模型：流式无可见文本时，降级为非流式请求拉完整结构化响应
        # （OpenAI 兼容服务对图片模型通常只在非流式返回里暴露 message.content 数组）
        output_images: list[dict[str, Any]] = []
        model_name = (mp.model or "").lower()
        is_image_model = "image" in model_name or "vision" in model_name
        if is_image_model and not "".join(texts).strip():
            try:
                resp_content = await self._nonstream_final(
                    url, headers, messages, mp.model
                )
                text_images = _parse_multimodal_content(resp_content)
                output_images = text_images["images"]
                # 非流式的文本部分可能就是模型生成的说明
                if text_images["text"].strip():
                    texts.append(text_images["text"].lstrip("\n"))
                    # 流式已结束，单独推送一次 text/delta 让前端显示
                    emit("message/delta", {"text": text_images["text"].lstrip("\n")})
            except Exception as exc:  # 非流式降级不应让整条回复失败
                emit("message/reasoning/delta", {"text": f"\n[图片响应解析失败：{exc}]"})

        # 把图片逐条推送为独立 message/image 事件（前端流式气泡能即时显示）
        for img in output_images:
            emit("message/image", img)

        return "".join(texts), finish, "".join(reasonings), output_images

    async def _stream_once(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        emit: EventCallback,
        *,
        live: bool = False,
    ) -> tuple[str, str, list[dict[str, Any]], str]:
        """执行一次流式请求；返回 (本轮可见文本, 推理, 工具调用列表, 结束原因)。

        - live=True（最终回答轮）：可见文本直接以 message/delta 推送到气泡；
        - live=False（工具轮）：过程叙述先推送到气泡，一旦出现 <tool_call> 立即发
          message/reset 收回气泡内容并把已展示的叙述转入 reasoning（思考卡片），
          保证最终气泡里只保留真正面向用户的回答。
        """
        import httpx

        collected: list[str] = []
        reasoning_parts: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        finish = "completed"
        usage: dict[str, Any] | None = None
        # 未开启 tool parser 的部署会把工具调用写成 <tool_call> 文本，这里流式剥离
        tool_filter = _InlineToolFilter()
        bubble_open = True
        started = False
        cancel_event = self.context.cancel_event
        interrupted = False

        def check_cancel() -> bool:
            nonlocal interrupted
            if cancel_event is not None and cancel_event.is_set():
                interrupted = True
                return True
            return False

        def consume(chunk: str) -> None:
            nonlocal started
            if not chunk:
                return
            if not started:
                # 丢弃每轮开头的纯空白（模板会让模型以 \n\n 起头）
                stripped = chunk.lstrip()
                if not stripped:
                    return
                started = True
                chunk = stripped
            collected.append(chunk)
            if live or bubble_open:
                emit("message/delta", {"text": chunk})
            else:
                emit("message/reasoning/delta", {"text": chunk})

        def maybe_retract() -> None:
            # 首次出现内联工具标记（<tool_call> XML）：收回气泡里的过程叙述，转入思考卡片
            nonlocal bubble_open
            if tool_filter.opened and bubble_open and not live:
                bubble_open = False
                emit("message/reset", {})
                shown = "".join(collected)
                if shown:
                    emit("message/reasoning/delta", {"text": shown})

        def maybe_retract_standard() -> None:
            # 首次出现标准 OpenAI tool_calls delta：同样收回气泡里的过程叙述
            nonlocal bubble_open
            if bubble_open and not live:
                bubble_open = False
                emit("message/reset", {})
                shown = "".join(collected)
                if shown:
                    emit("message/reasoning/delta", {"text": shown})

        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0)) as client:
            # 请求流末尾附带 usage，用于 token 用量统计（OpenAI 兼容服务支持该字段）
            request_payload = {**payload, "stream_options": {"include_usage": True}}
            async with client.stream("POST", url, headers=headers, json=request_payload) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode("utf-8", "replace")[:300]
                    raise RuntimeError(f"HTTP {resp.status_code}: {body}")
                async for line in resp.aiter_lines():
                    if check_cancel():
                        break
                    if not line.startswith("data: "):
                        continue
                    data = line[6:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    # 用量块通常出现在流末尾（choices 为空），只保留最后一次
                    if isinstance(chunk.get("usage"), dict):
                        usage = chunk["usage"]
                    choice = (chunk.get("choices") or [{}])[0]
                    delta_obj = choice.get("delta") or {}
                    # 推理增量：兼容 vLLM reasoning_content 与部分实现的 reasoning 字段
                    reasoning_delta = (
                        delta_obj.get("reasoning_content") or delta_obj.get("reasoning") or ""
                    )
                    if reasoning_delta and self.context.thinking:
                        reasoning_parts.append(reasoning_delta)
                        emit("message/reasoning/delta", {"text": reasoning_delta})
                    delta = delta_obj.get("content") or ""
                    if delta:
                        consume(tool_filter.feed(delta))
                        maybe_retract()
                    # 标准 tool_calls delta：同样触发 retract 收回气泡里的过程叙述
                    for tc in delta_obj.get("tool_calls") or []:
                        idx = tc.get("index", 0)
                        slot = calls.setdefault(
                            idx,
                            {
                                "id": "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            },
                        )
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            slot["function"]["arguments"] += fn["arguments"]
                        # 第一个标准 tool_call 出现时，立即收回气泡
                        maybe_retract_standard()
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]
        rest = tool_filter.flush()
        if rest:
            consume(rest)
            maybe_retract()
        ordered = [calls[i] for i in sorted(calls)]
        ordered.extend(tool_filter.calls)

        def _estimate_tokens(text: str) -> int:
            """粗略估算 token 数：中文 1.5 字符/token，英文 4 字符/token，混合取平均。"""
            if not text:
                return 0
            chinese = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
            other = len(text) - chinese
            return max(1, int(chinese / 1.5 + other / 4))

        output_text = "".join(collected)
        if usage:
            prompt_tokens = int(usage.get("prompt_tokens") or 0)
            completion_tokens = int(usage.get("completion_tokens") or 0)
            total_tokens = int(usage.get("total_tokens") or 0) or prompt_tokens + completion_tokens
        else:
            # 模型没返回 usage（很多自定义 endpoint 不支持），用字符数估算
            prompt_text = ""
            try:
                for msg in (payload.get("messages") or []):
                    if isinstance(msg.get("content"), str):
                        prompt_text += msg["content"] + "\n"
                    elif isinstance(msg.get("content"), list):
                        for block in msg["content"]:
                            if isinstance(block, dict) and block.get("type") == "text":
                                prompt_text += (block.get("text") or "") + "\n"
            except Exception:
                prompt_text = ""
            prompt_tokens = _estimate_tokens(prompt_text)
            completion_tokens = _estimate_tokens(output_text)
            total_tokens = prompt_tokens + completion_tokens

        if total_tokens:
            emit(
                "turn/usage",
                {
                    "model": str(payload.get("model") or ""),
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total_tokens,
                },
            )
        if interrupted:
            finish = "interrupted"
        return "".join(collected), "".join(reasoning_parts), ordered, finish

    async def _stream_text(self, text: str, emit: EventCallback) -> None:
        """按小块推送 message/delta，模拟流式输出。"""
        chunk = 24
        for i in range(0, len(text), chunk):
            emit("message/delta", {"text": text[i : i + chunk]})
            await asyncio.sleep(0)  # 让出事件循环，保证 SSE 实时性

    async def _dashscope_image_generate(
        self,
        base_url: str,
        headers: dict[str, str],
        prompt: str,
        model: str,
        emit: EventCallback,
    ) -> tuple[str, str, str, list[dict[str, Any]]]:
        """DashScope 多模态图片生成 endpoint 适配。

        该 endpoint 不走 chat/completions，请求体为 DashScope 原生格式：
          {model, input:{messages:[...]}, parameters:{size,n}}
        响应里 output.results[*].url 可能是 data URI 或可直接下载的 http URL。
        """
        import httpx

        # compatible-mode 结尾改写为 aigc multimodal endpoint
        endpoint = base_url
        for suffix in ("/compatible-mode/v1", "/v1"):
            if endpoint.endswith(suffix):
                endpoint = endpoint[: -len(suffix)]
                break
        endpoint = endpoint.rstrip("/") + "/api/v1/services/aigc/multimodal-generation/generation"

        body = {
            "model": model,
            "input": {
                "messages": [
                    {"role": "user", "content": [{"type": "text", "text": prompt}]}
                ]
            },
            "parameters": {"n": 1},
        }
        emit("message/reasoning/delta", {"text": "🎨 正在生成图片…\n"})
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0)) as client:
            resp = await client.post(endpoint, headers=headers, json=body)
            if resp.status_code != 200:
                detail = resp.text[:400]
                raise RuntimeError(f"HTTP {resp.status_code}: {detail}")
            data = resp.json()

        results = (((data.get("output") or {}).get("results")) or [])
        task_status = ((data.get("output") or {}).get("task_status") or "").upper()
        # DashScope 图片模型实际返回 OpenAI 兼容的 choices 结构：
        # output.choices[0].message.content = [{type:"image", image:"https://..."}]
        choices = (data.get("output") or {}).get("choices") or []
        images: list[dict[str, Any]] = []
        final_text = ""
        # 1) 新版 choices[*].message.content 结构
        for choice in choices:
            msg = choice.get("message") or {}
            content = msg.get("content")
            if isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    ptype = str(part.get("type") or "").lower()
                    if ptype == "image":
                        url = part.get("image") or (part.get("image_url") or {}).get("url") or ""
                        parsed = _parse_image_url(url)
                        if parsed:
                            images.append(parsed)
                    elif ptype == "text":
                        # 图片模型偶尔会附带解释性文本
                        if not final_text:
                            final_text = str(part.get("text") or "")
            elif isinstance(content, str) and not final_text:
                final_text = content
        # 2) 兼容旧式 results 结构
        if not images:
            for item in results:
                img_url = item.get("url") or (item.get("image") or {}).get("url") or ""
                parsed = _parse_image_url(img_url)
                if parsed:
                    images.append(parsed)
                elif item.get("b64_image"):
                    images.append({"mimeType": item.get("mimeType") or "image/png", "data": item["b64_image"]})

        # 同步推送为独立 message/image 事件 + 结束提示
        emit("message/reasoning/delta", {"text": f"✅ 已生成 {len(images)} 张图片\n"})
        for img in images:
            emit("message/image", img)

        return (
            final_text or (f"已根据你的提示生成了 {len(images)} 张图片，展示在下方 👇" if images else ""),
            "completed",
            "",
            images,
        )

    async def _nonstream_final(
        self,
        url: str,
        headers: dict[str, str],
        messages: list[dict[str, Any]],
        model: str,
    ) -> dict[str, Any]:
        """非流式请求拉完整结构化响应，用于图片生成模型。

        流式接口对图片模型常常不暴露最终 message.content 数组，需用 stream=false
        再拉一次，才能拿到 choices[0].message.content=[{type:"text"/"image_url"},...]。
        """
        import httpx

        payload: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0)) as client:
            async with client.post(url, headers=headers, json=payload) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode("utf-8", "replace")[:300]
                    raise RuntimeError(f"非流式请求 HTTP {resp.status_code}: {body}")
                return json.loads(await resp.aread())

    def _summarize(self, text: str, images: list[ContentBlock], files: list[ContentBlock]) -> str:
        mp = self.context.model_params
        lines = [
            f"[dsh-local] provider={mp.provider} model={mp.model}"
            + (f" effort={mp.reasoning_effort}" if mp.reasoning_effort else "")
            + (f" max_tokens={mp.max_tokens}" if mp.max_tokens else ""),
        ]
        if self.context.system_prompt:
            lines.append(f"[preset] {self.context.system_prompt[:80]}")
        lines.append(f"[echo] {text}" if text else "[echo] (无文本输入)")
        for idx, img in enumerate(images, 1):
            lines.append(f"[image#{idx}] mimeType={img.get('mimeType')} bytes≈{len(img.get('data', '')) * 3 // 4}")
        for f in files:
            lines.append(f"[attachment] {f.get('name')} -> {f.get('path')}")
        return "\n".join(lines)

    async def close(self) -> None:  # 保持与 SDK 门面一致
        return None


def _split_blocks(blocks: list[ContentBlock]) -> tuple[str, list[ContentBlock], list[ContentBlock]]:
    """拆分内容块：文本拼接、图片块、附件块（type=file，由 API 层落盘后注入）。"""
    texts: list[str] = []
    images: list[ContentBlock] = []
    files: list[ContentBlock] = []
    for b in blocks:
        t = b.get("type")
        if t == "text":
            texts.append(b.get("text", ""))
        elif t == "image":
            images.append(b)
        elif t == "file":
            files.append(b)
    return "\n".join(x for x in texts if x), images, files


def _parse_multimodal_content(resp: dict[str, Any]) -> dict[str, Any]:
    """从 OpenAI 兼容完整响应里抽取多模态消息内容。

    兼容两种 content 形态：
    - 纯字符串 content → 视作文本
    - 结构化数组 content → [{type:"text", text:...}, {type:"image_url", image_url:{url:...}}]
      image_url.url 可能是 data URI（data:image/png;base64,xxxx）或可直接访问的 http(s) 地址

    返回 {"text": str, "images": [{mimeType, data? , url?}]}。
    """
    choice = (resp.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content = msg.get("content")
    text_parts: list[str] = []
    image_blocks: list[dict[str, Any]] = []

    if isinstance(content, str):
        text_parts.append(content)
    elif isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                continue
            ptype = str(part.get("type") or "").lower()
            if ptype == "text":
                text_parts.append(str(part.get("text") or ""))
            elif ptype == "image_url":
                img_url = (part.get("image_url") or {}).get("url") or ""
                parsed = _parse_image_url(img_url)
                if parsed:
                    image_blocks.append(parsed)
            elif ptype == "image":
                # 某些实现用 type=image + data/{mimeType}
                image_blocks.append({
                    "mimeType": str(part.get("mimeType") or part.get("mime_type") or "image/png"),
                    "data": str(part.get("data") or ""),
                })
    # response_format=image_url 时模型有时把图片放在 message 的某个 image_url 字段
    # 或者 content 全是 image_url 但无 type 字段
    if not image_blocks:
        direct_url = (msg.get("image_url") or {}).get("url") or ""
        parsed = _parse_image_url(direct_url)
        if parsed:
            image_blocks.append(parsed)

    return {"text": "\n".join(text_parts), "images": image_blocks}


def _parse_image_url(img_url: str) -> dict[str, Any] | None:
    """解析 image_url.url —— data URI 拆 mimeType + base64；http(s) URL 原样返回。"""
    if not img_url:
        return None
    if img_url.startswith("data:"):
        # data:image/png;base64,xxxxx
        head, _, tail = img_url.partition(",")
        mime = head[5:]  # 去掉 "data:"
        # 去掉 ";base64"
        mime = mime.split(";", 1)[0] if ";" in mime else mime
        return {"mimeType": mime or "image/png", "data": tail}
    if img_url.startswith(("http://", "https://")):
        return {"mimeType": "image/png", "url": img_url}
    return None


def _split_full_tool_name(full_name: str) -> tuple[str, str]:
    """mcp__<server>__<tool> -> (server, tool)。工具名本身可含下划线。"""
    parts = full_name.split("__", 2)
    if len(parts) != 3 or parts[0] != "mcp":
        raise ValueError(f"非法 MCP 工具名: {full_name}")
    return parts[1], parts[2]
