"""OIDC 客户端：Issuer 元数据发现、授权地址拼装、授权码换令牌、拉取用户信息。

端点全部由 `{issuer}/.well-known/openid-configuration` 自动发现，配置里不再单独维护。
state 使用 HMAC 自签名（带时间戳），无需服务端会话即可防 CSRF。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import httpx

from ..config import settings
from ..models import OidcConfig

STATE_TTL_SECONDS = 600
DISCOVERY_TTL_SECONDS = 600

_discovery_cache: dict[str, tuple[float, dict]] = {}


class OidcError(Exception):
    """OIDC 流程中的可预期错误。"""


def _secret() -> bytes:
    # 安全：同 security.py，不硬编码可预测密钥；未配置时生成临时随机值兜底。
    key = getattr(settings, "secret_key", "") or ""
    if not key.strip():
        import secrets

        key = secrets.token_hex(32)
    return key.encode("utf-8")


def _sign(payload: str) -> str:
    return hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()[:32]


def make_state() -> str:
    ts = str(int(time.time()))
    return f"{ts}.{_sign(ts)}"


def verify_state(state: str) -> bool:
    try:
        ts, sig = state.split(".", 1)
        issued = int(ts)
    except (ValueError, AttributeError):
        return False
    if not hmac.compare_digest(sig, _sign(ts)):
        return False
    return 0 <= time.time() - issued <= STATE_TTL_SECONDS


async def discover(issuer_url: str) -> dict:
    """读取并缓存 OIDC 元数据。"""
    issuer = (issuer_url or "").strip().rstrip("/")
    if not issuer:
        raise OidcError("Issuer URL 未配置")
    cached = _discovery_cache.get(issuer)
    if cached and time.time() - cached[0] < DISCOVERY_TTL_SECONDS:
        return cached[1]
    url = f"{issuer}/.well-known/openid-configuration"
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            resp = await client.get(url)
    except Exception as exc:  # noqa: BLE001
        raise OidcError(f"无法访问 OIDC 元数据：{exc}") from exc
    if resp.status_code >= 400:
        raise OidcError(f"获取 OIDC 元数据失败：HTTP {resp.status_code}")
    try:
        meta = resp.json()
    except ValueError as exc:
        raise OidcError("OIDC 元数据不是合法 JSON") from exc
    if not meta.get("authorization_endpoint") or not meta.get("token_endpoint"):
        raise OidcError("OIDC 元数据缺少 authorization_endpoint 或 token_endpoint")
    _discovery_cache[issuer] = (time.time(), meta)
    return meta


def build_authorize_url(cfg: OidcConfig, meta: dict, state: str) -> str:
    endpoint = meta["authorization_endpoint"]
    params = {
        "client_id": cfg.client_id,
        "redirect_uri": cfg.redirect_uri,
        "response_type": "code",
        "scope": cfg.scope or "openid profile email",
        "state": state,
    }
    sep = "&" if "?" in endpoint else "?"
    return f"{endpoint}{sep}{urlencode(params)}"


async def exchange_code(cfg: OidcConfig, meta: dict, code: str) -> dict:
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": cfg.redirect_uri,
        "client_id": cfg.client_id,
        "client_secret": cfg.client_secret,
    }
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(meta["token_endpoint"], data=data)
    except Exception as exc:  # noqa: BLE001
        raise OidcError(f"请求令牌端点失败：{exc}") from exc
    if resp.status_code >= 400:
        raise OidcError(f"换取令牌失败：HTTP {resp.status_code} {resp.text[:200]}")
    try:
        return resp.json()
    except ValueError as exc:
        raise OidcError("令牌端点返回的不是合法 JSON") from exc


def _decode_jwt_payload(token: str) -> dict:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload.encode()).decode())
    except Exception:  # noqa: BLE001
        return {}


async def fetch_claims(cfg: OidcConfig, meta: dict, tokens: dict) -> dict:
    """优先用 userinfo 端点，取不到时退回解析 id_token 的声明。"""
    endpoint = meta.get("userinfo_endpoint")
    access_token = tokens.get("access_token")
    if endpoint and access_token:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    endpoint, headers={"Authorization": f"Bearer {access_token}"}
                )
            if resp.status_code < 400:
                return resp.json()
        except Exception:  # noqa: BLE001
            pass
    id_token = tokens.get("id_token")
    if id_token:
        claims = _decode_jwt_payload(id_token)
        if claims:
            return claims
    raise OidcError("无法获取 OIDC 用户信息")
