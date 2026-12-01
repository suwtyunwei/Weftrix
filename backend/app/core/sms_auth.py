"""手机验证码登录：验证码生成、限流、校验与短信下发。

短信通道由「设置 → 安全与权限 → 短信平台」中的配置决定：

- ``debug``   本地调试：验证码写日志，并按需回传给前端（仅内网自测）
- ``webhook`` 自定义网关：POST ``{phone, code, ttl}``
- ``huawei``  华为云短信（WSSE 鉴权 + batchSendSms）
- ``aliyun``  阿里云短信（RPC 签名 + SendSms）

未配置或配置不完整时自动回退到调试模式，保证内网部署仍可登录。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

from ..config import settings

logger = logging.getLogger(__name__)

_PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
_lock = threading.Lock()
_codes: dict[str, dict[str, Any]] = {}
_MAX_ATTEMPTS = 5

# 各短信平台展示信息（前端据此渲染表单与提示）
PROVIDERS: dict[str, dict[str, str]] = {
    "debug": {
        "label": "调试模式",
        "description": "不发真实短信，验证码写入服务端日志并回传前端，仅用于内网自测",
    },
    "webhook": {
        "label": "自定义网关",
        "description": "把验证码 POST 给自建短信网关，适配任意第三方服务商",
    },
    "huawei": {
        "label": "华为云",
        "description": "华为云消息&短信服务（MSGSMS），WSSE 鉴权 + 模板发送",
    },
    "aliyun": {
        "label": "阿里云",
        "description": "阿里云短信服务（Dysmsapi），AK 签名 + 模板发送",
    },
}


class SmsError(Exception):
    """短信验证码相关错误：参数、频率、发送失败或校验失败。"""


def normalize_phone(raw: str) -> str:
    """去掉空格、短横线与 +86 前缀，校验中国大陆手机号格式。"""
    phone = re.sub(r"[\s-]", "", (raw or "").strip())
    if phone.startswith("+86"):
        phone = phone[3:]
    elif phone.startswith("86") and len(phone) == 13:
        phone = phone[2:]
    if not _PHONE_RE.match(phone):
        raise SmsError("请输入正确的 11 位手机号")
    return phone


def mask_secret(value: str) -> str:
    """密钥掩码：保留前 4 与后 4 位，中间固定 ****。"""
    text = (value or "").strip()
    if not text:
        return ""
    if len(text) <= 8:
        return "****"
    return f"{text[:4]}****{text[-4:]}"


def resolve_secret(submitted: str, saved: str) -> str:
    """空值或掩码值都视为「沿用已保存的密钥」。"""
    value = (submitted or "").strip()
    if not value or "****" in value:
        return saved or ""
    return value


# ---------------------------------------------------------------- 配置读取
def get_config(db: Any) -> Any:
    """读取短信配置单例行，不存在时按环境变量初始化默认行。

    首次创建时沿用 ``AIOPS_SMS_LOGIN_ENABLED``，保证升级前依赖环境变量开启
    手机验证码登录的部署行为不变；之后以页面配置为准。
    """
    from ..models import SmsConfig

    cfg = db.get(SmsConfig, "default")
    if cfg is None:
        cfg = SmsConfig(
            id="default",
            enabled=settings.sms_login_enabled,
            provider="debug",
            code_ttl_sec=settings.sms_code_ttl_sec,
            resend_sec=settings.sms_resend_sec,
        )
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def is_login_enabled(db: Any | None = None) -> bool:
    """手机验证码登录是否开放：优先读数据库配置，读不到时回退环境变量。"""
    try:
        from ..database import SessionLocal

        with SessionLocal() as session:
            return bool(get_config(session).enabled)
    except Exception:  # noqa: BLE001 - 数据库异常时保持环境变量语义
        return settings.sms_login_enabled


def _ttl_and_resend(cfg: Any | None) -> tuple[int, int]:
    ttl = int(getattr(cfg, "code_ttl_sec", 0) or 0) or settings.sms_code_ttl_sec
    resend = int(getattr(cfg, "resend_sec", 0) or 0) or settings.sms_resend_sec
    return max(30, ttl), max(10, resend)


# ---------------------------------------------------------------- 通道实现
def _post_json(url: str, payload: dict, headers: dict, timeout: float = 10.0) -> dict:
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.post(url, json=payload, headers=headers or None)
    except httpx.HTTPError as exc:
        raise SmsError(f"短信发送失败：{exc}")
    if resp.status_code >= 400:
        detail = (resp.text or "")[:200]
        raise SmsError(f"短信网关返回 HTTP {resp.status_code}：{detail}")
    try:
        return resp.json()
    except Exception:
        return {}


def _send_webhook(cfg: Any, phone: str, code: str, ttl: int) -> None:
    url = (getattr(cfg, "webhook_url", "") or "").strip()
    if not url:
        raise SmsError("请先填写短信网关地址（Webhook URL）")
    headers = {"Content-Type": "application/json"}
    token = (getattr(cfg, "webhook_token", "") or "").strip()
    if token:
        headers["X-Auth-Token"] = token
    _post_json(url, {"phone": phone, "code": code, "ttl": ttl}, headers)


def _aliyun_percent(value: str) -> str:
    """阿里云 RPC 签名要求的 RFC3986 编码。"""
    return quote(str(value), safe="~").replace("*", "%2A").replace("%7E", "~")


def aliyun_signature(params: dict[str, str], access_key_secret: str) -> str:
    """按阿里云 RPC 规则计算 Signature（HMAC-SHA1 + Base64）。"""
    canonical = "&".join(f"{_aliyun_percent(k)}={_aliyun_percent(v)}" for k, v in sorted(params.items()))
    string_to_sign = f"GET&%2F&{_aliyun_percent(canonical)}"
    digest = hmac.new(
        f"{access_key_secret}&".encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def _send_aliyun(cfg: Any, phone: str, code: str) -> None:
    key_id = (getattr(cfg, "aliyun_access_key_id", "") or "").strip()
    key_secret = (getattr(cfg, "aliyun_access_key_secret", "") or "").strip()
    sign_name = (getattr(cfg, "aliyun_sign_name", "") or "").strip()
    template_code = (getattr(cfg, "aliyun_template_code", "") or "").strip()
    if not (key_id and key_secret and sign_name and template_code):
        raise SmsError("阿里云短信配置不完整，请填写 AccessKey、短信签名与模板 Code")
    param_name = (getattr(cfg, "template_param", "code") or "code").strip() or "code"
    params: dict[str, str] = {
        "AccessKeyId": key_id,
        "Action": "SendSms",
        "Format": "JSON",
        "PhoneNumbers": phone,
        "RegionId": (getattr(cfg, "aliyun_region", "") or "cn-hangzhou").strip() or "cn-hangzhou",
        "SignName": sign_name,
        "SignatureMethod": "HMAC-SHA1",
        "SignatureNonce": uuid.uuid4().hex,
        "SignatureVersion": "1.0",
        "TemplateCode": template_code,
        "TemplateParam": json.dumps({param_name: code}, ensure_ascii=False),
        "Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "Version": "2017-05-25",
    }
    params["Signature"] = aliyun_signature(params, key_secret)
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get("https://dysmsapi.aliyuncs.com/", params=params)
    except httpx.HTTPError as exc:
        raise SmsError(f"无法连接阿里云短信服务：{exc}")
    if resp.status_code >= 400:
        raise SmsError(f"阿里云短信服务返回 HTTP {resp.status_code}")
    try:
        data = resp.json()
    except Exception:
        raise SmsError("阿里云短信服务返回非 JSON 内容")
    if str(data.get("Code")) != "OK":
        message = data.get("Message") or data.get("Code") or "未知错误"
        raise SmsError(f"阿里云短信发送失败：{message}")


def huawei_wsse_headers(app_key: str, app_secret: str) -> dict[str, str]:
    """华为云 WSSE 鉴权头（UsernameToken + PasswordDigest）。"""
    nonce = uuid.uuid4().hex
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = base64.b64encode(
        hashlib.sha256(f"{nonce}{created}{app_secret}".encode("utf-8")).digest()
    ).decode("utf-8")
    return {
        "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": 'WSSE realm="SDP",profile="UsernameToken",type="Appkey"',
        "X-WSSE": (
            f'UsernameToken Username="{app_key}",PasswordDigest="{digest}",'
            f'Nonce="{nonce}",Created="{created}"'
        ),
    }


def _send_huawei(cfg: Any, phone: str, code: str) -> None:
    app_key = (getattr(cfg, "huawei_app_key", "") or "").strip()
    app_secret = (getattr(cfg, "huawei_app_secret", "") or "").strip()
    sender = (getattr(cfg, "huawei_sender", "") or "").strip()
    signature = (getattr(cfg, "huawei_signature", "") or "").strip()
    template_id = (getattr(cfg, "huawei_template_id", "") or "").strip()
    url = (getattr(cfg, "huawei_app_url", "") or "").strip()
    if not (app_key and app_secret and sender and template_id and url):
        raise SmsError("华为云短信配置不完整，请填写 AppKey、AppSecret、通道号与模板 ID")
    data = {
        "from": sender,
        "to": f"+86{phone}",
        "templateId": template_id,
        "templateParas": json.dumps([code], ensure_ascii=False),
    }
    if signature:
        data["signature"] = signature
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            resp = client.post(url, data=data, headers=huawei_wsse_headers(app_key, app_secret))
    except httpx.HTTPError as exc:
        raise SmsError(f"无法连接华为云短信服务：{exc}")
    if resp.status_code >= 400:
        raise SmsError(f"华为云短信服务返回 HTTP {resp.status_code}")
    try:
        payload = resp.json()
    except Exception:
        raise SmsError("华为云短信服务返回非 JSON 内容")
    rows = payload.get("result")
    if isinstance(rows, list) and rows:
        status = str(rows[0].get("status") or "")
        if status and status != "000000":
            raise SmsError(f"华为云短信发送失败：{status}")
        return
    code_value = str(payload.get("code") or "")
    if code_value and code_value != "000000":
        raise SmsError(f"华为云短信发送失败：{payload.get('description') or code_value}")


def send_code(cfg: Any | None, phone: str, code: str) -> tuple[bool, str]:
    """按配置下发短信，返回 (是否真实下发, 错误信息)。配置不完整时回退调试模式。"""
    provider = str(getattr(cfg, "provider", "debug") or "debug").strip().lower()
    ttl, _resend = _ttl_and_resend(cfg)
    if cfg is None or not getattr(cfg, "enabled", False) or provider == "debug":
        logger.warning("短信通道为调试模式，验证码（%s）为 %s", phone, code)
        return False, ""
    try:
        if provider == "webhook":
            _send_webhook(cfg, phone, code, ttl)
        elif provider == "aliyun":
            _send_aliyun(cfg, phone, code)
        elif provider == "huawei":
            _send_huawei(cfg, phone, code)
        else:
            raise SmsError(f"不支持的短信平台：{provider}")
        return True, ""
    except SmsError as exc:
        logger.warning("短信下发失败（%s）：%s", provider, exc)
        return False, str(exc)


# ---------------------------------------------------------------- 验证码
def issue_code(phone: str) -> dict[str, Any]:
    """生成并下发验证码；返回有效期、重发间隔与（调试模式的）验证码。"""
    from ..database import SessionLocal

    with SessionLocal() as db:
        cfg = get_config(db)
        ttl, resend = _ttl_and_resend(cfg)
        debug_allowed = cfg is None or str(cfg.provider) in ("debug", "") or not cfg.enabled

    now = time.time()
    with _lock:
        record = _codes.get(phone)
        if record:
            remain = int(record["sent_at"] + resend - now)
            if remain > 0:
                raise SmsError(f"发送过于频繁，请 {remain} 秒后重试")
        # 安全：用 secrets 模块生成密码学安全的验证码，避免 random 可被预测。
        code = f"{secrets.randbelow(1000000):06d}"
        _codes[phone] = {
            "code": code,
            "sent_at": now,
            "expires_at": now + ttl,
            "attempts": 0,
        }

    delivered, error = send_code(cfg, phone, code)
    if not delivered and not error:
        logger.warning("未配置短信网关，手机验证码（%s）为 %s", phone, code)
    return {
        "expires_in": ttl,
        "resend_in": resend,
        "debug_code": code if (not delivered and settings.sms_debug_code and debug_allowed) else "",
        "delivered": delivered,
        "error": error,
    }


def verify_code(phone: str, code: str) -> None:
    """校验验证码：过期、错误次数超限或错误都抛出可读异常。"""
    value = (code or "").strip()
    with _lock:
        record = _codes.get(phone)
        if not record:
            raise SmsError("请先获取验证码")
        if time.time() > record["expires_at"]:
            _codes.pop(phone, None)
            raise SmsError("验证码已过期，请重新获取")
        if record["attempts"] >= _MAX_ATTEMPTS:
            _codes.pop(phone, None)
            raise SmsError("验证码错误次数过多，请重新获取")
        if value != record["code"]:
            record["attempts"] += 1
            raise SmsError("验证码不正确")
        _codes.pop(phone, None)
