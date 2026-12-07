"""模型故障切换：错误分类、主备模型候选与切换轨迹。

独立模块，供单 Agent（run_manager）、多 Agent 成员与队长汇总（agent_team）
共同调用，避免「路由 / 切换」逻辑散落在各个调用点。

设计要点：
- 只有可恢复错误（连接失败、超时、限流、5xx）才在同一模型上重试；
- 不可重试错误（鉴权、参数、模型不存在、上下文超限）立即切换备用模型，
  不浪费一次完整等待；
- 备用模型可跨 Provider：候选来自 model_configs 表，不硬编码任何模型名；
- 有副作用的调用（已产生工具调用）不再整体重跑，防止工具被重复执行；
- 每次失败 / 切换 / 成功都写入轨迹，供执行详情展示。
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Sequence

from sqlalchemy.orm import Session

from ..models import ModelConfig
from .dsh_runtime import ModelParams

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------ 错误分类
# 可恢复（同模型重试有意义）的特征
_RETRYABLE_HINTS: tuple[str, ...] = (
    "timeout",
    "timed out",
    "connect",
    "connection",
    "network",
    "unreachable",
    "reset by peer",
    "broken pipe",
    "temporarily",
    "overloaded",
    "rate limit",
    "too many requests",
    "server error",
    "internal server error",
    "bad gateway",
    "service unavailable",
    "gateway timeout",
    "econnreset",
    "econnrefused",
    "remote end closed",
    "429",
    "500",
    "502",
    "503",
    "504",
)

# 不可恢复（重试无意义，但可以换模型 / 换 Provider 试试）的特征
_NON_RETRYABLE_HINTS: tuple[str, ...] = (
    "401",
    "403",
    "400",
    "404",
    "422",
    "unauthorized",
    "forbidden",
    "invalid api key",
    "incorrect api key",
    "authentication",
    "permission denied",
    "model not found",
    "does not exist",
    "bad request",
    "invalid parameter",
    "invalid_request_error",
    "context length",
    "maximum context",
    "max context",
    "token limit",
    "quota exceeded",
    "insufficient_quota",
    "billing",
    "content policy",
    "content_filter",
)


@dataclass
class ErrorVerdict:
    """一次模型调用失败的分类结果。"""

    retryable: bool
    kind: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {"retryable": self.retryable, "kind": self.kind, "message": self.message}


def _excerpt(text: str, limit: int = 300) -> str:
    text = (text or "").strip().replace("\n", " ")
    return text if len(text) <= limit else f"{text[:limit]}…"


def classify_error(exc: BaseException | str) -> ErrorVerdict:
    """把异常 / 错误文本归类为可重试与不可重试。

    - 连接类、超时、限流、5xx → retryable=True（先同模型重试，再换备用）；
    - 鉴权、参数、模型不存在、上下文超限、额度不足 → retryable=False
      （直接切换备用模型，避免无意义重试）；
    - 无法识别时按可重试处理一次，避免网络抖动被误判为永久失败。
    """
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return ErrorVerdict(True, "timeout", "模型请求超时")
    raw = str(exc or "").strip()
    low = raw.lower()
    for hint in _NON_RETRYABLE_HINTS:
        if hint in low:
            return ErrorVerdict(False, _kind_of(hint), _excerpt(raw) or hint)
    for hint in _RETRYABLE_HINTS:
        if hint in low:
            return ErrorVerdict(True, _kind_of(hint), _excerpt(raw) or hint)
    return ErrorVerdict(True, "unknown", _excerpt(raw) or type(exc).__name__)


def _kind_of(hint: str) -> str:
    if hint in ("timeout", "timed out"):
        return "timeout"
    if hint in ("401", "403", "unauthorized", "forbidden", "invalid api key", "incorrect api key", "authentication", "permission denied"):
        return "auth"
    if hint in ("rate limit", "too many requests", "429", "quota exceeded", "insufficient_quota", "billing"):
        return "rate_limit"
    if hint in ("context length", "maximum context", "max context", "token limit"):
        return "context_overflow"
    if hint in ("model not found", "does not exist", "404"):
        return "not_found"
    if hint in ("connect", "connection", "network", "unreachable", "reset by peer", "broken pipe", "econnreset", "econnrefused", "remote end closed"):
        return "connection"
    if hint in ("500", "502", "503", "504", "server error", "internal server error", "bad gateway", "service unavailable", "gateway timeout", "overloaded"):
        return "server"
    return "bad_request"


# ------------------------------------------------------------------ 候选与策略
@dataclass
class Candidate:
    """一个可尝试的模型候选（主模型或备用模型）。"""

    params: ModelParams
    config_id: str | None = None
    label: str = ""
    role: str = "primary"  # primary | backup

    def as_dict(self) -> dict[str, Any]:
        return {
            "config_id": self.config_id,
            "label": self.label or self.params.model,
            "model": self.params.model,
            "provider": self.params.provider,
            "role": self.role,
        }


@dataclass
class FailoverPolicy:
    """故障切换策略：是否启用、备用顺序、重试次数与单次超时。"""

    enabled: bool = False
    backup_model_ids: list[str] = field(default_factory=list)
    retries: int = 1
    timeout_s: int = 0

    @classmethod
    def from_config(cls, cfg: Any) -> "FailoverPolicy":
        """从 AgentTeamConfig 读取；旧版本配置缺字段时按关闭处理。"""
        if cfg is None:
            return cls()
        ids = getattr(cfg, "failover_model_ids", None) or []
        if not isinstance(ids, (list, tuple)):
            ids = []
        # 未落库的对象取不到列默认值（None），按「重试 1 次」处理以兼容 0.1.0 行为
        retries = getattr(cfg, "failover_retries", 1)
        retries = 1 if retries is None else int(retries)
        timeout_s = getattr(cfg, "failover_timeout_s", 0)
        timeout_s = 0 if timeout_s is None else int(timeout_s)
        return cls(
            enabled=bool(getattr(cfg, "failover_enabled", False)),
            backup_model_ids=[str(item) for item in ids if str(item or "").strip()],
            retries=max(0, retries),
            timeout_s=max(0, timeout_s),
        )


def params_from_model_config(cfg: ModelConfig) -> ModelParams:
    """ModelConfig → ModelParams（与既有运行时参数一一对应）。"""
    return ModelParams(
        provider=cfg.provider,
        model=cfg.model,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        reasoning_effort=cfg.reasoning_effort,
        max_tokens=cfg.max_tokens,
    )


def _dedupe_key(params: ModelParams) -> tuple[str, str, str]:
    return (params.provider or "", params.model or "", params.base_url or "")


def collect_backups(
    db: Session, policy: FailoverPolicy, *, skip: ModelParams | None = None
) -> list[Candidate]:
    """按配置顺序加载备用模型，去重并跳过与主模型等价的配置。"""
    if not policy.enabled or not policy.backup_model_ids:
        return []
    seen: set[tuple[str, str, str]] = set()
    if skip is not None:
        seen.add(_dedupe_key(skip))
    out: list[Candidate] = []
    for model_id in policy.backup_model_ids:
        cfg = db.get(ModelConfig, model_id)
        if cfg is None:
            logger.warning("备用模型配置不存在: %s", model_id)
            continue
        params = params_from_model_config(cfg)
        key = _dedupe_key(params)
        if key in seen:
            continue
        seen.add(key)
        out.append(Candidate(params=params, config_id=cfg.id, label=cfg.name, role="backup"))
    return out


def build_candidates(
    db: Session,
    policy: FailoverPolicy,
    primary: ModelParams,
    *,
    primary_config_id: str | None = None,
    primary_label: str = "主模型",
) -> list[Candidate]:
    """组装候选顺序：主模型在前，备用模型按配置顺序在后。"""
    candidates = [
        Candidate(
            params=primary,
            config_id=primary_config_id,
            label=primary_label,
            role="primary",
        )
    ]
    candidates.extend(collect_backups(db, policy, skip=primary))
    return candidates


# ------------------------------------------------------------------ 执行引擎
@dataclass
class _AttemptRecord:
    attempt: int
    candidate: Candidate
    outcome: str  # failed | switched | success
    kind: str = ""
    reason: str = ""
    elapsed_ms: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "attempt": self.attempt,
            "model": self.candidate.params.model,
            "provider": self.candidate.params.provider,
            "config_id": self.candidate.config_id,
            "label": self.candidate.label,
            "role": self.candidate.role,
            "outcome": self.outcome,
            "kind": self.kind,
            "reason": self.reason,
            "elapsed_ms": self.elapsed_ms,
        }


async def run_with_failover(
    call: Callable[[Candidate], Awaitable[Any]],
    candidates: Sequence[Candidate],
    policy: FailoverPolicy,
    *,
    on_event: Callable[[str, dict[str, Any]], None] | None = None,
    guard: Callable[[], bool] | None = None,
    classify: Callable[[BaseException], ErrorVerdict] | None = None,
    attempt_timeout: float | None = None,
) -> tuple[Any, Candidate, list[dict[str, Any]]]:
    """按主备顺序执行调用，返回（结果, 实际使用的候选, 切换轨迹）。

    - ``call`` 抛异常表示本次尝试失败；
    - ``guard`` 返回 True 表示已经产生副作用（工具调用等），此时不再重跑；
    - 可重试错误先在同一候选上重试 ``policy.retries`` 次，再切换下一个候选；
    - 不可重试错误直接切换下一个候选；
    - 全部候选失败则抛出最后一次异常。
    """
    if not candidates:
        raise ValueError("run_with_failover 至少需要一个候选模型")
    classifier = classify or classify_error
    attempts: list[_AttemptRecord] = []
    last_exc: BaseException | None = None
    last_verdict: ErrorVerdict | None = None
    order = 0

    for idx, cand in enumerate(candidates):
        same_model_retries = policy.retries if cand.role == "primary" else 0
        for retry in range(same_model_retries + 1):
            order += 1
            started = time.perf_counter()
            try:
                coro = call(cand)
                if attempt_timeout and attempt_timeout > 0:
                    result = await asyncio.wait_for(coro, timeout=attempt_timeout)
                else:
                    result = await coro
                elapsed = int((time.perf_counter() - started) * 1000)
                attempts.append(
                    _AttemptRecord(order, cand, "success", elapsed_ms=elapsed)
                )
                return result, cand, [item.as_dict() for item in attempts]
            except asyncio.CancelledError:
                raise
            except BaseException as exc:  # noqa: BLE001 - 失败要分类后决定重试或切换
                last_exc = exc
                verdict = last_verdict = classifier(exc)
                elapsed = int((time.perf_counter() - started) * 1000)
                attempts.append(
                    _AttemptRecord(
                        order,
                        cand,
                        "failed",
                        kind=verdict.kind,
                        reason=verdict.message,
                        elapsed_ms=elapsed,
                    )
                )
                logger.warning(
                    "模型调用失败 model=%s kind=%s retryable=%s: %s",
                    cand.params.model,
                    verdict.kind,
                    verdict.retryable,
                    verdict.message,
                )
                # 已产生副作用时不重跑，直接抛出，避免工具被重复执行
                if guard is not None and guard():
                    raise
                if verdict.retryable and retry < same_model_retries:
                    continue
                break

        # 当前候选放弃：还有备用模型时推送切换记录，供执行详情实时展示
        if idx < len(candidates) - 1 and on_event is not None:
            nxt = candidates[idx + 1]
            on_event(
                "model/failover",
                {
                    "from_model": cand.params.model,
                    "from_provider": cand.params.provider,
                    "to_model": nxt.params.model,
                    "to_provider": nxt.params.provider,
                    "to_label": nxt.label,
                    "kind": (last_verdict.kind if last_verdict else "unknown"),
                    "reason": (last_verdict.message if last_verdict else "模型调用失败"),
                },
            )

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("模型调用失败且没有可用候选")
