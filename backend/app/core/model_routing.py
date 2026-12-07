"""任务级智能路由：按策略在多 Agent 成员之间挑选最合适的模型。

与既有 ``model_router``（会话级 Auto 调度）互补：

- ``model_router`` 面向单条用户消息，按视觉 / 复杂 / 快速 / 回退选择；
- 本模块面向「团队任务」，按质量 / 速度 / 成本策略为一轮任务选模型，
  并把「为什么选它」记录下来，供执行详情展示。

约束：
- 候选只来自 ``model_configs`` 表，不硬编码任何具体模型名称；
- 策略通过 ``register_strategy`` 注册，新增策略无需改动调用方；
- 打分只使用配置里真实存在的字段（reasoning_effort / max_tokens /
  is_active）与通用能力关键词，便于后续替换为真实价格 / 上下文长度。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from sqlalchemy.orm import Session

from ..models import ModelConfig
from .model_router import _COMPLEX_KEYWORDS, _available_models, _image_models, _text_models

logger = logging.getLogger(__name__)

# 通用能力关键词（能力描述，不是具体模型名）
_QUALITY_HINTS: tuple[str, ...] = (
    "pro",
    "max",
    "ultra",
    "reasoning",
    "thinking",
    "large",
    "sonnet",
    "opus",
    "72b",
    "70b",
    "32b",
    "27b",
    "4o",
)
_SPEED_HINTS: tuple[str, ...] = (
    "flash",
    "lite",
    "mini",
    "turbo",
    "small",
    "fast",
    "instant",
    "nano",
    "air",
    "8b",
    "7b",
    "1.5b",
)
_CHEAP_HINTS: tuple[str, ...] = (
    "flash",
    "lite",
    "mini",
    "nano",
    "small",
    "air",
    "8b",
    "7b",
    "local",
    "ollama",
    "free",
)

DEFAULT_STRATEGY = "quality"


@dataclass
class TaskProfile:
    """任务画像：用于判断复杂度是否需要在速度 / 成本策略里让位给质量。"""

    text: str
    complexity: int = 0
    long_text: bool = False


@dataclass
class RouteDecision:
    """路由结果：选中的模型配置 + 策略 + 可读原因。"""

    model: ModelConfig | None
    strategy: str
    reason: str

    def as_dict(self) -> dict[str, object]:
        return {
            "model_config_id": self.model.id if self.model else None,
            "model_name": self.model.name if self.model else "",
            "model": self.model.model if self.model else "",
            "provider": self.model.provider if self.model else "",
            "strategy": self.strategy,
            "reason": self.reason,
        }


StrategyFn = Callable[[ModelConfig], float]
_STRATEGIES: dict[str, StrategyFn] = {}


def register_strategy(name: str, scorer: StrategyFn, *, override: bool = False) -> None:
    """注册路由策略（扩展点）；同名策略默认拒绝覆盖。"""
    key = (name or "").strip().lower()
    if not key:
        raise ValueError("路由策略名不能为空")
    if key in _STRATEGIES and not override:
        raise ValueError(f"路由策略已存在：{key}")
    _STRATEGIES[key] = scorer


def available_strategies() -> list[str]:
    return sorted(_STRATEGIES)


def _hits(name: str, hints: tuple[str, ...]) -> int:
    return sum(1 for hint in hints if hint in name)


def quality_score(m: ModelConfig) -> float:
    """质量分：推理能力 / 输出上限 / 能力关键词。"""
    name = (m.model or "").lower()
    score = 25.0 * _hits(name, _QUALITY_HINTS)
    effort = (m.reasoning_effort or "").lower()
    score += {"max": 24.0, "high": 18.0, "medium": 8.0}.get(effort, 0.0)
    if m.max_tokens:
        score += min(20.0, float(m.max_tokens) / 8192.0 * 10.0)
    if m.is_active:
        score += 3.0
    return score


def speed_score(m: ModelConfig) -> float:
    """速度分：轻量关键词 / 低推理档位 / 较小输出上限。"""
    name = (m.model or "").lower()
    score = 30.0 * _hits(name, _SPEED_HINTS)
    effort = (m.reasoning_effort or "").lower()
    if effort in ("", "low"):
        score += 10.0
    if m.max_tokens and m.max_tokens <= 4096:
        score += 5.0
    if m.is_active:
        score += 2.0
    return score


def cost_score(m: ModelConfig) -> float:
    """成本分：无价格字段时，用「轻量 / 本地 / 低推理档」作为成本代理。

    打分只反映相对取向，不代表真实单价；后续接入价格字段后可直接替换本函数，
    调用方与前端无需改动。
    """
    name = (m.model or "").lower()
    score = 30.0 * _hits(name, _CHEAP_HINTS)
    effort = (m.reasoning_effort or "").lower()
    if effort in ("", "low"):
        score += 12.0
    elif effort == "medium":
        score += 4.0
    elif effort in ("high", "max"):
        score -= 25.0
    if m.max_tokens and m.max_tokens <= 4096:
        score += 4.0
    return score


register_strategy("quality", quality_score)
register_strategy("speed", speed_score)
register_strategy("cost", cost_score)


def _profile(text: str) -> TaskProfile:
    low = (text or "").lower()
    complexity = sum(1 for kw in _COMPLEX_KEYWORDS if kw in low)
    return TaskProfile(text=text or "", complexity=complexity, long_text=len(text or "") > 400)


def _looks_visual(text: str, has_images: bool) -> bool:
    """仅当明确携带图片时才走视觉路由。

    团队任务文本里出现「画图 / 图片」等词时，多为任务描述而非视觉请求，
    这里不按关键词推断，避免把编码 / 文档类任务误路由到图像模型。
    """
    return bool(has_images)


def _describe(m: ModelConfig, strategy: str) -> str:
    bits: list[str] = [f"{m.name}（{m.provider} · {m.model}）"]
    labels = {
        "quality": "质量优先",
        "speed": "速度优先",
        "cost": "成本优先",
    }
    bits.insert(0, labels.get(strategy, f"{strategy} 策略"))
    if m.reasoning_effort:
        bits.append(f"推理档位 {m.reasoning_effort}")
    if m.max_tokens:
        bits.append(f"输出上限 {m.max_tokens}")
    if m.is_active:
        bits.append("当前默认模型")
    return "，".join(bits)


def route(
    db: Session,
    task_text: str,
    strategy: str = DEFAULT_STRATEGY,
    *,
    has_images: bool = False,
) -> RouteDecision:
    """按策略为一个任务选择模型；任何异常都回退到质量策略，绝不阻断执行。"""
    key = (strategy or DEFAULT_STRATEGY).strip().lower()
    models = _available_models(db)
    if not models:
        return RouteDecision(None, key, "没有可用的模型配置")

    # 视觉任务优先交给具备图像能力的模型（与既有 Auto 调度保持一致）
    if _looks_visual(task_text, has_images):
        image_models = _image_models(models)
        if image_models:
            chosen = image_models[0]
            return RouteDecision(chosen, key, f"任务包含视觉需求，选择多模态模型：{_describe(chosen, key)}")

    candidates = _text_models(models) or models
    scorer = _STRATEGIES.get(key)
    if scorer is None:
        logger.warning("未知路由策略 %s，回退 %s", key, DEFAULT_STRATEGY)
        key = DEFAULT_STRATEGY
        scorer = _STRATEGIES[key]

    profile = _profile(task_text)
    ranked = sorted(candidates, key=lambda m: (scorer(m), quality_score(m)), reverse=True)
    chosen = ranked[0]
    reason = _describe(chosen, key)

    # 速度 / 成本优先但任务复杂时，在同策略前 3 个候选里优先质量更高的模型
    if key != "quality" and profile.complexity >= 3 and len(ranked) > 1:
        top = ranked[:3]
        better = max(top, key=quality_score)
        if better.id != chosen.id and quality_score(better) > quality_score(chosen):
            chosen = better
            reason = (
                f"{_describe(chosen, key)}；任务复杂度较高（命中 {profile.complexity} 个复杂特征），"
                f"在同策略候选中优先保证质量"
            )

    return RouteDecision(chosen, key, reason)
