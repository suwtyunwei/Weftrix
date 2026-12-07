"""会话工作区文件工具：agent 可以在会话隔离目录内真实创建 / 读取 / 删除文件。

工作区根目录：``{settings.workspace}/sessions/{session_id}``
- 所有相对路径都以此为基准；
- 绝对路径、``..`` 逃逸、软链接越界一律拒绝；
- 读写都有大小上限，避免把超大 / 二进制内容灌进模型上下文。
"""
from __future__ import annotations

import os
import shutil
import string
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import settings

# 单次读取上限（超出截断），避免超大文件撑爆上下文
_MAX_READ_BYTES = 200_000
# 单次写入上限
_MAX_WRITE_BYTES = 2_000_000
# 目录一次最多列举的条目数
_MAX_ENTRIES = 500

# 注入给模型的 OpenAI tools 规格（fs__ 为内置命名空间）
FS_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "fs__list_files",
            "description": "列出当前会话工作区内的文件与目录。path 为相对工作区根目录的目录路径，留空表示根目录。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "相对工作区根目录的目录路径，如 docs；留空表示根目录",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fs__read_file",
            "description": "读取当前会话工作区内的文本文件内容。path 为相对工作区根目录的文件路径。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区根目录的文件路径，如 notes/todo.md"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fs__write_file",
            "description": (
                "在当前会话工作区内创建或覆盖写入文本文件；父目录不存在会自动创建。"
                "用户要求「新建一个文件」「保存为 xxx」时必须调用本工具真实落盘。"
                "生成 .docx 请用 office__create_word，生成 .xlsx 请用 office__create_excel。"
                "调用成功后必须在最终回复中用 Markdown 链接把文件交给用户。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区根目录的文件路径，如 notes/todo.md"},
                    "content": {"type": "string", "description": "要写入的完整文本内容"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fs__mkdir",
            "description": "在当前会话工作区内创建目录（支持多级，已存在则不报错）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区根目录的目录路径，如 reports/2026"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fs__delete_file",
            "description": "删除当前会话工作区内的文件或目录（目录会递归删除）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区根目录的文件 / 目录路径"},
                },
                "required": ["path"],
            },
        },
    },
]


def _safe_id(session_id: str) -> str:
    safe = "".join(ch for ch in str(session_id or "") if ch.isalnum() or ch in "-_")
    if not safe:
        raise ValueError("非法会话 ID")
    return safe


def _bound_root(workspace_dir: str) -> Path:
    """解析会话绑定的工作区目录：绝对路径直接使用，相对路径限制在平台工作区内。"""
    raw = str(workspace_dir).strip()
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate.resolve()
    base = settings.workspace.resolve()
    root = (base / raw.replace("\\", "/").strip("/")).resolve()
    if root == base or base not in root.parents:
        raise PermissionError("工作区目录必须位于平台工作区根目录内，或使用绝对路径")
    return root


def session_root(session_id: str, workspace_dir: str | None = None) -> Path:
    """会话工作区根目录。

    - 绑定了 workspace_dir：用绑定目录（允许绝对路径，相对路径限制在 settings.workspace 内）
    - 未绑定：直接用 settings.workspace 根目录（Agent 直接操作项目文件）
    """
    if workspace_dir:
        root = _bound_root(workspace_dir)
    else:
        root = settings.workspace.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def workspace_display(session_id: str, workspace_dir: str | None = None) -> str:
    if workspace_dir:
        return str(_bound_root(workspace_dir))
    return str(settings.workspace.resolve())


def resolve_member(
    session_id: str, rel: str | None, workspace_dir: str | None = None
) -> tuple[Path, Path]:
    """把相对路径解析到工作区内，越界直接拒绝。"""
    root = session_root(session_id, workspace_dir)
    raw = str(rel or "").strip().replace("\\", "/").strip("/")
    if raw in ("", "."):
        return root, root
    candidate = (root / raw).resolve()
    if candidate != root and root not in candidate.parents:
        raise PermissionError(f"路径越界：{rel} 不在当前会话工作区内")
    return root, candidate


def _rel(root: Path, target: Path) -> str:
    return "" if target == root else target.relative_to(root).as_posix()


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024 / 1024:.1f} MB"


# ---------- 下载链接（公共，供所有文件产出工具复用） ----------

# 对外智能体没有平台登录态，下载链接需要携带该智能体的凭证；
# 由公开聊天入口写入当前上下文，工具生成链接时自动切换。
_PUBLIC_DOWNLOAD: ContextVar[tuple[str, str] | None] = ContextVar(
    "public_download", default=None
)


def set_public_download(agent_id: str, token: str) -> None:
    _PUBLIC_DOWNLOAD.set((agent_id, token))


def clear_public_download() -> None:
    _PUBLIC_DOWNLOAD.set(None)


def download_url(session_id: str, rel: str) -> str:
    """生成工作区文件的 API 下载 URL（路径做 URL 编码，兼容中文/空格文件名）。"""
    from urllib.parse import quote

    public = _PUBLIC_DOWNLOAD.get()
    if public:
        agent_id, token = public
        return (
            f"/api/public/agents/{agent_id}/workspace/{session_id}/download"
            f"?token={quote(token, safe='')}&path={quote(rel, safe='/')}"
        )
    return f"/api/workspace/sessions/{session_id}/download?path={quote(rel, safe='/')}"


def download_hint(session_id: str, rel: str, size: int | None = None) -> str:
    """给工具执行结果追加下载提示，指导模型在最终回复中输出 Markdown 链接。"""
    url = download_url(session_id, rel)
    name = Path(rel).name
    size_part = f"（{format_size(size)}）" if size is not None else ""
    return (
        f"\n文件路径：{rel}{size_part}\n"
        f"下载链接：{url}\n"
        "请在最终回复中用 Markdown 链接把文件交给用户，格式："
        f"[下载 {name}]({url})"
    )


def list_dir(
    session_id: str, rel: str | None = "", workspace_dir: str | None = None
) -> dict[str, Any]:
    root, target = resolve_member(session_id, rel, workspace_dir)
    if not target.exists():
        raise FileNotFoundError(f"目录不存在：{rel or '/'}")
    if target.is_file():
        raise NotADirectoryError(f"{rel} 是文件，不是目录")
    entries = sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    items: list[dict[str, Any]] = []
    for entry in entries[:_MAX_ENTRIES]:
        try:
            stat = entry.stat()
            size = 0 if entry.is_dir() else stat.st_size
            modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        except OSError:
            size, modified = 0, ""
        items.append(
            {
                "name": entry.name,
                "path": _rel(root, entry),
                "is_dir": entry.is_dir(),
                "size": size,
                "modified_at": modified,
            }
        )
    return {
        "root": workspace_display(session_id, workspace_dir),
        "path": _rel(root, target),
        "items": items,
        "truncated": len(entries) > _MAX_ENTRIES,
    }


def read_file(
    session_id: str, rel: str, workspace_dir: str | None = None
) -> dict[str, Any]:
    root, target = resolve_member(session_id, rel, workspace_dir)
    if not target.exists():
        raise FileNotFoundError(f"文件不存在：{rel}")
    if target.is_dir():
        raise IsADirectoryError(f"{rel} 是目录，不是文件")
    size = target.stat().st_size
    data = target.read_bytes()
    truncated = len(data) > _MAX_READ_BYTES
    data = data[:_MAX_READ_BYTES]
    binary = b"\x00" in data[:8192]
    return {
        "path": _rel(root, target),
        "size": size,
        "truncated": truncated,
        "binary": binary,
        "content": "" if binary else data.decode("utf-8", "replace"),
    }


def write_file(
    session_id: str, rel: str, content: str, workspace_dir: str | None = None
) -> dict[str, Any]:
    root, target = resolve_member(session_id, rel, workspace_dir)
    if target == root or target.is_dir():
        raise IsADirectoryError(f"{rel} 是目录，不能写入文件")
    data = (content or "").encode("utf-8")
    if len(data) > _MAX_WRITE_BYTES:
        raise ValueError(
            f"内容过大（{format_size(len(data))}），单次写入上限 {format_size(_MAX_WRITE_BYTES)}"
        )
    existed = target.exists()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {
        "root": workspace_display(session_id, workspace_dir),
        "path": _rel(root, target),
        "size": len(data),
        "created": not existed,
    }


def make_dir(
    session_id: str, rel: str, workspace_dir: str | None = None
) -> dict[str, Any]:
    root, target = resolve_member(session_id, rel, workspace_dir)
    if target == root:
        raise ValueError("目录路径不能为空")
    existed = target.exists()
    target.mkdir(parents=True, exist_ok=True)
    return {
        "root": workspace_display(session_id, workspace_dir),
        "path": _rel(root, target),
        "created": not existed,
    }


def remove_entry(
    session_id: str, rel: str, workspace_dir: str | None = None
) -> dict[str, Any]:
    root, target = resolve_member(session_id, rel, workspace_dir)
    if target == root:
        raise ValueError("不允许删除工作区根目录")
    if not target.exists():
        raise FileNotFoundError(f"文件不存在：{rel}")
    is_dir = target.is_dir()
    if is_dir:
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"path": _rel(root, target), "is_dir": is_dir}


def summary(session_id: str, workspace_dir: str | None = None) -> dict[str, Any]:
    root = session_root(session_id, workspace_dir)
    file_count = 0
    total_size = 0
    for entry in root.rglob("*"):
        if not entry.is_file():
            continue
        file_count += 1
        try:
            total_size += entry.stat().st_size
        except OSError:
            continue
    return {
        "root": workspace_display(session_id, workspace_dir),
        "file_count": file_count,
        "total_size": total_size,
    }


async def execute_fs_tool(
    session_id: str, full_name: str, args: dict[str, Any], workspace_dir: str | None = None
) -> str:
    """执行 fs__ 内置工具，返回回灌给模型的人类可读结果。"""
    action = full_name.split("__", 1)[1] if "__" in full_name else full_name
    rel = str(args.get("path") or "").strip()

    if action == "list_files":
        data = list_dir(session_id, rel, workspace_dir)
        header = f"工作区目录：{data['path'] or '/'}（{len(data['items'])} 项）\n根目录：{data['root']}"
        if not data["items"]:
            return header + "\n（目录为空）"
        lines = [header]
        for item in data["items"]:
            if item["is_dir"]:
                lines.append(f"[目录] {item['name']}/")
            else:
                lines.append(f"[文件] {item['name']}  {format_size(item['size'])}")
        if data["truncated"]:
            lines.append(f"…（仅显示前 {_MAX_ENTRIES} 项）")
        return "\n".join(lines)

    if action == "read_file":
        data = read_file(session_id, rel, workspace_dir)
        if data["binary"]:
            return f"文件 {data['path']} 疑似二进制（{format_size(data['size'])}），暂不支持读取。"
        header = f"文件：{data['path']}（{format_size(data['size'])}）"
        if data["truncated"]:
            header += f"，仅显示前 {format_size(_MAX_READ_BYTES)}"
        return f"{header}\n---\n{data['content'] or '（空文件）'}"

    if action == "write_file":
        data = write_file(session_id, rel, str(args.get("content") or ""), workspace_dir)
        verb = "已创建文件" if data["created"] else "已更新文件"
        base = f"{verb}：{data['path']}（{format_size(data['size'])}）\n工作区路径：{data['root']}/{data['path']}"
        return base + download_hint(session_id, rel, data["size"])

    if action == "mkdir":
        data = make_dir(session_id, rel, workspace_dir)
        return f"{'已创建目录' if data['created'] else '目录已存在'}：{data['path']}"

    if action == "delete_file":
        data = remove_entry(session_id, rel, workspace_dir)
        return f"已删除{'目录' if data['is_dir'] else '文件'}：{data['path']}"

    raise ValueError(f"未知的文件工具: {full_name}")


def platform_root() -> Path:
    return settings.workspace.resolve()


def _roots() -> list[dict[str, str]]:
    """目录选择器的快捷入口：系统盘符 + 用户目录 + 平台工作区。"""
    roots: list[dict[str, str]] = []
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            drive = f"{letter}:\\"
            if os.path.exists(drive):
                roots.append({"name": f"{letter}:", "path": drive})
    else:
        roots.append({"name": "/", "path": "/"})
    roots.append({"name": "用户目录", "path": str(Path.home())})
    roots.append({"name": "平台工作区", "path": str(settings.workspace)})
    return roots


def browse_dirs(path: str | None = "") -> dict[str, Any]:
    """浏览本机目录（供工作区文件夹选择器使用）。

    - path 为空：返回快捷入口（盘符 / 用户目录 / 平台工作区）；
    - path 为绝对路径：直接浏览该目录；
    - path 为相对路径：相对平台工作区根目录解析。
    """
    raw = str(path or "").strip()
    if not raw:
        return {"path": "", "parent": None, "roots": _roots(), "items": []}

    candidate = Path(raw)
    if candidate.is_absolute():
        target = candidate.resolve()
    else:
        base = platform_root()
        target = (base / raw.replace("\\", "/").strip("/")).resolve()
        if target != base and base not in target.parents:
            raise PermissionError("目录超出平台工作区范围")

    if not target.exists():
        raise FileNotFoundError(f"目录不存在：{raw}")
    if not target.is_dir():
        raise NotADirectoryError(f"{raw} 不是目录")

    items: list[dict[str, str]] = []
    for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        items.append({"name": entry.name, "path": str(entry)})
        if len(items) >= _MAX_ENTRIES:
            break
    parent = str(target.parent) if target.parent != target else None
    return {
        "path": str(target),
        "parent": parent,
        "roots": _roots(),
        "items": items,
    }


def bind_workspace(path: str) -> dict[str, Any]:
    """校验并创建会话绑定的工作区目录，返回规范化后的路径。"""
    raw = str(path or "").strip()
    if not raw:
        raise ValueError("工作区目录不能为空")
    target = _bound_root(raw)
    if target == settings.workspace.resolve():
        raise PermissionError("不能直接使用平台工作区根目录")
    target.mkdir(parents=True, exist_ok=True)
    base = platform_root()
    stored = str(target) if Path(raw).is_absolute() else _rel(base, target)
    return {"workspace_dir": stored, "root": str(target)}
