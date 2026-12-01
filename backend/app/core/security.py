"""认证与安全：HMAC 签名令牌 + FastAPI 依赖。

令牌格式：base64url(username).exp_ts.signature，无状态、可校验过期。
SECRET 通过 AIOPS_SECRET_KEY 配置，默认开发密钥（生产必须覆盖）。
SSE（EventSource）与 <img> 无法携带请求头，故支持 ?token= 查询参数；
/api/files 保持公开（附件访问），其余 API 一律要求认证。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..config import settings

TOKEN_TTL_SECONDS = 7 * 24 * 3600  # 7 天

_bearer = HTTPBearer(auto_error=False)


def _secret() -> bytes:
    # 安全：不使用可预测的硬编码密钥；config 模块在未设置 AIOPS_SECRET_KEY 时
    # 已生成随机密钥，此处直接取用（极端兜底也生成临时随机值，绝不回退到公开常量）。
    key = getattr(settings, "secret_key", "") or ""
    if not key.strip():
        import secrets

        key = secrets.token_hex(32)
    return key.encode("utf-8")


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()


def verify_password(password: str, salt: str, expected: str) -> bool:
    return hmac.compare_digest(hash_password(password, salt), expected)


def issue_token(username: str) -> str:
    exp = int(time.time()) + TOKEN_TTL_SECONDS
    payload = f"{username}.{exp}"
    sig = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{base64.urlsafe_b64encode(payload.encode()).decode()}.{sig}"


def verify_token(token: str) -> str:
    """校验令牌，返回用户名；失败抛 401。"""
    try:
        payload_b64, sig = token.rsplit(".", 1)
        payload = base64.urlsafe_b64decode(payload_b64.encode()).decode()
        username, exp_s = payload.rsplit(".", 1)
        expected = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError("bad signature")
        if int(exp_s) < time.time():
            raise ValueError("token expired")
        return username
    except Exception:
        raise HTTPException(status_code=401, detail="令牌无效或已过期") from None


def resolve_identity(token: str) -> tuple[str, set[str] | None]:
    """解析令牌为 (用户名, 权限范围)。

    - 登录会话令牌：权限范围返回 None，表示拥有该用户全部角色权限；
    - 个人访问令牌：返回令牌声明的权限子集（与用户权限取交集后生效）；
    - 令牌无效 / 过期 / 已撤销：抛 401。
    """
    from .user_tokens import is_api_token, lookup_token

    if not is_api_token(token):
        return verify_token(token), None
    hit = lookup_token(token)
    if hit is None:
        raise HTTPException(status_code=401, detail="访问令牌无效、已过期或已撤销")
    return hit


async def require_auth(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """认证依赖：优先 Authorization: Bearer，其次 ?token=（SSE 场景）。

    个人访问令牌同样可用；其权限范围写入请求上下文，供 has_permission
    等接口内部判断时自动收敛，避免令牌越权。
    """
    from .rbac import set_active_token_scopes

    token = credentials.credentials if credentials else request.query_params.get("token")
    if not token:
        raise HTTPException(status_code=401, detail="未登录")
    username, scopes = resolve_identity(token)
    set_active_token_scopes(scopes)
    return username


def assert_session(db: Any, session_id: str, username: str) -> Any:
    """校验会话归属与权限，返回 ChatSession；失败抛 404 / 403。

    规则：
    - admin 可访问所有会话
    - user_id 为空视为历史兼容（旧数据未绑定 owner），登录用户均可访问
    - 其余会话仅 owner 可访问
    """
    from ..models import ChatSession

    session = db.get(ChatSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    if username != "admin" and session.user_id not in (None, username):
        raise HTTPException(status_code=403, detail="无权访问该会话")
    return session
