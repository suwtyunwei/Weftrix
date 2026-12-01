"""系统审计采集：HTTP 中间件 + 后台线程批量落库。

设计要点：
- 只记录已登录用户的 `/api/**` 业务请求，未登录请求不落审计；
- 轮询类只读接口（正在推理列表、未读数等）与审计页自身查询跳过，避免噪音；
- 采集在内存队列完成，由后台线程批量写入，避免同步写库拖慢接口响应；
- 模块 / 动作按路径与方法做中文语义映射，便于页面直接展示。
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Any

from fastapi import Request
from starlette.responses import Response

from .security import resolve_identity

# 完全跳过的前缀：登录相关单独记录、审计页自身不记录、静态与探活不记录
_SKIP_PREFIXES = (
    "/api/audit",
    "/api/auth",
    "/api/health",
    "/api/files",
    "/api/openapi",
    "/api/docs",
    "/api/platform",
)

# 轮询/探活类路径：不产生有价值的审计信息
_SKIP_PATHS = (
    "/api/chat/active-runs",
    # 侧栏用量卡片的常驻心跳（60s 一次），不属于用户主动操作
    "/api/usage/stats",
)

_MODULE_RULES: tuple[tuple[str, str], ...] = (
    ("/api/chat", "对话"),
    ("/api/sessions", "会话"),
    ("/api/traces", "运行轨迹"),
    ("/api/agent-teams", "多 Agent"),
    ("/api/models", "模型配置"),
    ("/api/presets", "Agent 预设"),
    ("/api/mcp", "MCP"),
    ("/api/plugins", "插件"),
    ("/api/dsh-web", "插件运行"),
    ("/api/knowledge-base", "知识库"),
    ("/api/kb", "知识库"),
    ("/api/ldap", "LDAP"),
    ("/api/oidc", "OIDC"),
    ("/api/rbac", "权限管理"),
    ("/api/sms", "短信平台"),
    ("/api/memory", "记忆"),
    ("/api/usage", "用量统计"),
    ("/api/workspace", "工作区"),
)

_ACTION_LABELS = {
    "GET": "查看",
    "POST": "创建 / 执行",
    "PUT": "修改",
    "PATCH": "修改",
    "DELETE": "删除",
}

_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=5000)
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()

# 相同用户对同一只读接口的短时间重复访问（如侧栏 60s 轮询）只记一次
_DEDUP_WINDOW_SEC = 60.0
_recent_gets: dict[tuple[str, str, str], float] = {}
_recent_lock = threading.Lock()


def _is_duplicate_get(username: str, method: str, path: str, query: str) -> bool:
    if method.upper() != "GET":
        return False
    key = (username, path, query)
    now = time.monotonic()
    with _recent_lock:
        last = _recent_gets.get(key)
        if last is not None and now - last < _DEDUP_WINDOW_SEC:
            return True
        _recent_gets[key] = now
        if len(_recent_gets) > 2000:
            expired = [k for k, ts in _recent_gets.items() if now - ts >= _DEDUP_WINDOW_SEC]
            for k in expired:
                _recent_gets.pop(k, None)
    return False


def resolve_module(path: str) -> str:
    for prefix, name in _MODULE_RULES:
        if path.startswith(prefix):
            return name
    return "其他"


def resolve_action(method: str, path: str) -> str:
    """根据方法与路径推断可读的动作名。"""
    upper = method.upper()
    if upper == "POST" and "/runs" in path:
        return "发起对话"
    if path.endswith("/search"):
        return "检索"
    if "/export" in path:
        return "导出"
    if path.endswith("/test"):
        return "连接测试"
    if path.endswith("/sync"):
        return "同步"
    if path.endswith("/verify"):
        return "校验"
    return _ACTION_LABELS.get(upper, upper)


def _skip(path: str) -> bool:
    if any(path.startswith(prefix) for prefix in _SKIP_PREFIXES):
        return True
    if any(path.startswith(item) for item in _SKIP_PATHS):
        return True
    return "/stream" in path or "/events" in path


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


def _enqueue(item: dict[str, Any]) -> None:
    _ensure_worker()
    try:
        _queue.put_nowait(item)
    except queue.Full:
        # 审计积压时丢弃，绝不阻塞业务请求
        pass


def _ensure_worker() -> None:
    global _worker
    if _worker is not None and _worker.is_alive():
        return
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_consume, name="audit-writer", daemon=True)
            _worker.start()


def _consume() -> None:
    from ..database import SessionLocal
    from ..models import AuditLog

    while True:
        try:
            batch: list[dict[str, Any]] = [_queue.get(timeout=1.0)]
        except queue.Empty:
            continue
        while len(batch) < 80:
            try:
                batch.append(_queue.get_nowait())
            except queue.Empty:
                break
        try:
            with SessionLocal() as db:
                for item in batch:
                    db.add(AuditLog(**item))
                db.commit()
        except Exception:  # noqa: BLE001 - 审计写入失败不影响主流程
            pass


def log_event(
    *,
    username: str,
    module: str,
    action: str,
    method: str,
    path: str,
    status_code: int = 200,
    duration_ms: int = 0,
    ip: str = "",
    user_agent: str = "",
    query: str = "",
) -> None:
    """记录一条审计事件（同步入队，异步落库）。"""
    if not username:
        return
    _enqueue(
        {
            "username": username[:64],
            "module": module[:32],
            "action": action[:32],
            "method": method.upper()[:8],
            "path": path[:512],
            "query": (query or "")[:512],
            "status_code": int(status_code),
            "duration_ms": max(0, int(duration_ms)),
            "ip": ip[:64],
            "user_agent": (user_agent or "")[:256],
        }
    )


def record_login(request: Request, username: str, label: str) -> None:
    """显式记录一次成功登录（认证接口不经过通用中间件）。"""
    log_event(
        username=username,
        module="登录认证",
        action=label,
        method=request.method,
        path=request.url.path,
        status_code=200,
        ip=_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
        query=str(request.url.query),
    )


async def audit_middleware(request: Request, call_next) -> Response:
    """采集已登录用户的业务请求，登录事件由认证接口显式记录。"""
    path = request.url.path
    if (
        not path.startswith("/api/")
        or request.method == "OPTIONS"
        or _skip(path)
    ):
        return await call_next(request)

    header = request.headers.get("authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    token = token or request.query_params.get("token", "")
    if not token:
        return await call_next(request)
    # resolve_identity 同时支持登录会话令牌（base64.exp.sig）和个人访问令牌
    # （wf_pat_*），覆盖 API token 请求，避免审计静默跳过
    try:
        username, _scopes = resolve_identity(token)
    except Exception:  # noqa: BLE001 - 令牌无效时交由后续鉴权返回 401
        return await call_next(request)

    query_text = str(request.url.query)
    if _is_duplicate_get(username, request.method, path, query_text):
        return await call_next(request)

    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        log_event(
            username=username,
            module=resolve_module(path),
            action=resolve_action(request.method, path),
            method=request.method,
            path=path,
            status_code=status_code,
            duration_ms=int((time.perf_counter() - started) * 1000),
            ip=_client_ip(request),
            user_agent=request.headers.get("user-agent", ""),
            query=str(request.url.query),
        )
