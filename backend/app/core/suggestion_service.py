"""对话问题推荐服务：基于会话绑定的知识库生成引导问题。

内容来源（平台配置 source 二选一）：

1. ``kb``（默认）：纯规则生成——问答对真实问题 > 文档标题模板 > 切片高频
   关键词模板，零模型调用、稳定可测；
2. ``model``：调用默认模型，基于知识库文档标题与切片内容生成问题；结果按
   知识库缓存 10 分钟，生成失败时自动回退规则生成，不阻塞聊天。

轮换：refresh=True 时用随机种子打散候选池，同一知识库可「换一批」；
生效条件：平台开关开启 **且** 会话预设的 suggest_enabled 开启。
"""
from __future__ import annotations

import json
import logging
import random
import re
import time
from collections import Counter
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from ..models import (
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeQaPair,
    ModelConfig,
    SuggestQuestionSetting,
)

logger = logging.getLogger(__name__)

DEFAULT_ID = "default"
SOURCES = ("kb", "model")
MIN_BATCH, MAX_BATCH = 3, 8
# 候选池上限：足够轮换，又不至于在大会话上做无用功
MAX_POOL = 60
MAX_QA_SCAN = 30
MAX_DOC_SCAN = 12
MAX_CHUNK_SCAN = 80
QUESTION_MIN_LEN, QUESTION_MAX_LEN = 4, 80
# 模型生成：单次上下文预算与缓存
MODEL_CONTEXT_CHARS = 3000
MODEL_HISTORY_CHARS = 1600
MODEL_HISTORY_TURNS = 8
MODEL_TIMEOUT = 30.0
MODEL_CACHE_TTL = 600.0
MAX_MODEL_QUESTIONS = 20

# 文档标题 / 关键词的提问模板；同一锚点取多条模板增加候选多样性
_DOC_TEMPLATES = (
    "《{t}》主要讲了什么？",
    "帮我总结《{t}》的要点",
    "《{t}》里有哪些关键信息？",
)
_KEYWORD_TEMPLATES = (
    "关于{kw}有哪些内容？",
    "介绍一下{kw}相关的知识",
    "{kw}在知识库中是怎么描述的？",
)

# 提取关键词时排除的高频虚词与泛化词（避免「关于内容有哪些」这类无意义推荐）
_KEYWORD_STOP = {
    "我们", "你们", "他们", "一个", "一下", "这个", "那个", "什么", "怎么",
    "可以", "没有", "现在", "然后", "因为", "所以", "但是", "如果", "还是",
    "就是", "以及", "或者", "内容", "相关", "介绍", "描述", "信息", "知识",
    "文件", "系统", "进行", "使用", "通过", "对于", "关于", "需要", "可能",
    "出现", "问题", "情况", "时候", "如何", "为什么", "并且", "同时", "之间",
}

# 模型生成缓存：kb_id -> (时间戳, [question, ...])
_model_cache: dict[str, tuple[float, list[str]]] = {}

_MODEL_PROMPT = (
    "你是运维知识库的助手。请根据以下知识库内容，站在使用者角度提出 {n} 个"
    "最可能想问的问题。要求：每个问题一句话、以问号结尾、不要编号、"
    "不要重复、不要照抄原文句子。只输出 JSON 数组，例如 "
    '["问题1？","问题2？"]。知识库内容：\n{context}'
)

# 无知识库时：基于最近对话上下文预测用户的下一个问题
_MODEL_PROMPT_CTX = (
    "以下是用户与助手的最近对话记录。请站在用户角度，提出 {n} 个用户接下来"
    "最可能追问的问题。要求：与对话主题相关、每题一句话、以问号结尾、"
    "不要编号、不要重复。只输出 JSON 数组，例如 "
    '["问题1？","问题2？"]。最近对话：\n{context}'
)


# --------------------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------------------- #
def get_setting(db: Session) -> SuggestQuestionSetting:
    """读取全局推荐配置；不存在时创建默认行（默认关闭）。"""
    cfg = db.get(SuggestQuestionSetting, DEFAULT_ID)
    if cfg is None:
        cfg = SuggestQuestionSetting(id=DEFAULT_ID, enabled=False, source="kb", batch_size=5)
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def is_enabled(db: Session) -> bool:
    return bool(get_setting(db).enabled)


def update_setting(
    db: Session,
    *,
    enabled: bool | None = None,
    source: str | None = None,
    batch_size: int | None = None,
) -> SuggestQuestionSetting:
    cfg = get_setting(db)
    if enabled is not None:
        cfg.enabled = bool(enabled)
    if source is not None:
        if source not in SOURCES:
            raise ValueError(f"source 必须是 {'/'.join(SOURCES)} 之一")
        cfg.source = source
    if batch_size is not None:
        cfg.batch_size = max(MIN_BATCH, min(MAX_BATCH, int(batch_size)))
    cfg.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(cfg)
    return cfg


# --------------------------------------------------------------------------- #
# 生成
# --------------------------------------------------------------------------- #
def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _keywords(texts: list[str], top_n: int = 8) -> list[str]:
    """从切片文本提取高频关键词：ASCII 词 + 中文二元组，按词频排序。"""
    freq: Counter[str] = Counter()
    for text in texts:
        for word in re.findall(r"[a-zA-Z][a-zA-Z0-9_.-]{1,}", text or ""):
            word = word.lower().strip("._-")
            if len(word) >= 2 and word not in _KEYWORD_STOP:
                freq[word] += 1
        for seg in re.findall(r"[\u4e00-\u9fff]{2,}", text or ""):
            for i in range(len(seg) - 1):
                bigram = seg[i : i + 2]
                if bigram not in _KEYWORD_STOP:
                    freq[bigram] += 1
    # 出现 ≥2 次才算关键词；纯数字无意义
    ranked = [
        (kw, n)
        for kw, n in freq.items()
        if n >= 2 and not kw.isdigit()
    ]
    ranked.sort(key=lambda x: (-x[1], x[0]))
    return [kw for kw, _ in ranked[:top_n]]


def generate_for_kb(db: Session, kb: KnowledgeBase, *, seed: int, limit: int) -> list[dict]:
    """从单个知识库生成候选问题池，按 seed 打散后取前 limit 条。"""
    pool: list[dict] = []
    seen: set[str] = set()

    def _push(text: str, source: str) -> None:
        text = _norm(text)
        if not (QUESTION_MIN_LEN <= len(text) <= QUESTION_MAX_LEN):
            return
        key = text.lower()
        if key in seen:
            return
        seen.add(key)
        pool.append({"question": text, "source": source})

    if (kb.kb_type or "document") == "qa":
        # 问答库：直接用维护好的真实问题，推荐质量最高
        pairs = (
            db.query(KnowledgeQaPair)
            .filter(KnowledgeQaPair.kb_id == kb.id)
            .order_by(KnowledgeQaPair.created_at.desc())
            .limit(MAX_QA_SCAN)
            .all()
        )
        for pair in pairs:
            _push(pair.question, "qa")
    else:
        # 文档库：标题模板 + 切片关键词模板
        docs = (
            db.query(KnowledgeDocument)
            .filter(KnowledgeDocument.kb_id == kb.id, KnowledgeDocument.status == "ready")
            .order_by(KnowledgeDocument.created_at.desc())
            .limit(MAX_DOC_SCAN)
            .all()
        )
        titles: list[str] = []
        for doc in docs:
            title = _norm(doc.title or doc.filename or "")
            if title:
                titles.append(title)
        for title in titles:
            anchor = title if len(title) <= 30 else title[:30]
            for tpl in _DOC_TEMPLATES:
                _push(tpl.format(t=anchor), "doc")

        chunks = (
            db.query(KnowledgeChunk)
            .filter(KnowledgeChunk.kb_id == kb.id)
            .limit(MAX_CHUNK_SCAN)
            .all()
        )
        for kw in _keywords([c.content or "" for c in chunks]):
            for tpl in _KEYWORD_TEMPLATES:
                _push(tpl.format(kw=kw), "keyword")

    if not pool:
        return []
    random.Random(seed).shuffle(pool)
    return pool[: max(1, min(MAX_POOL, limit))]


async def build_questions(
    db: Session,
    *,
    dataset_id: str | None,
    dataset_name: str | None = None,
    refresh: bool = False,
    limit: int | None = None,
    source: str | None = None,
    history: list[str] | None = None,
) -> dict:
    """按会话预设配置生成一批推荐问题。

    返回 {"enabled": bool, "kb_name": str|None, "items": [{question, source}]}。

    - source=kb：需要会话预设绑定自有知识库（内容从知识库生成）；
    - source=model：知识库可选——绑定了以知识库内容为主，未绑定时基于
      最近对话上下文生成（history 参数传入会话历史消息文本）；
    - 开关关闭 / 第三方库(tp:前缀) 时返回空 items。
    """
    cfg = get_setting(db)
    result = {"enabled": bool(cfg.enabled), "kb_name": dataset_name, "items": []}
    if not cfg.enabled:
        return result
    src = source or cfg.source or "kb"
    if dataset_id and dataset_id.startswith("tp:"):
        # 第三方知识库（tp:<id>）无法直接读本地内容；model 来源可退回上下文生成
        if src != "model":
            return result
        dataset_id = None

    kb: KnowledgeBase | None = None
    if dataset_id:
        kb = db.get(KnowledgeBase, dataset_id)
        if kb is None or not kb.enabled:
            kb = None
            if src != "model":
                return result
        else:
            result["kb_name"] = dataset_name or kb.name

    n = limit or cfg.batch_size
    seed = random.randrange(2**31) if refresh else 0

    items: list[dict] = []
    if src == "model":
        cache_key = kb.id if kb is not None else None
        items = await generate_by_model(db, kb, limit=n, history=history, cache_key=cache_key)
    if not items:
        # model 来源失败/为空时回退规则生成（规则生成依赖知识库内容）
        if kb is None:
            return result
        items = generate_for_kb(db, kb, seed=seed, limit=n)
    result["items"] = items
    if result["items"]:
        logger.info(
            "[suggest] 生成 %d 条推荐问题 kb=%s source=%s refresh=%s",
            len(result["items"]), kb.name if kb else "(对话上下文)", src, refresh,
        )
    return result


# --------------------------------------------------------------------------- #
# 模型生成来源
# --------------------------------------------------------------------------- #
def _kb_context(db: Session, kb: KnowledgeBase) -> str:
    """组装给模型的知识库上下文：问答对问题优先，其次文档标题与切片摘要。"""
    parts: list[str] = []
    if (kb.kb_type or "document") == "qa":
        pairs = (
            db.query(KnowledgeQaPair)
            .filter(KnowledgeQaPair.kb_id == kb.id)
            .order_by(KnowledgeQaPair.created_at.desc())
            .limit(12)
            .all()
        )
        for pair in pairs:
            question = _norm(pair.question)
            answer = _norm(pair.answer or "")
            parts.append(f"问答：{question} 答：{answer[:80]}")
    docs = (
        db.query(KnowledgeDocument)
        .filter(KnowledgeDocument.kb_id == kb.id, KnowledgeDocument.status == "ready")
        .order_by(KnowledgeDocument.created_at.desc())
        .limit(MAX_DOC_SCAN)
        .all()
    )
    titles = [_norm(d.title or d.filename or "") for d in docs]
    titles = [t for t in titles if t]
    if titles:
        parts.append("文档标题：" + "、".join(titles[:10]))
    chunks = (
        db.query(KnowledgeChunk)
        .filter(KnowledgeChunk.kb_id == kb.id)
        .limit(30)
        .all()
    )
    for chunk in chunks[:8]:
        text = _norm(chunk.content or "")
        if text:
            parts.append(text[:200])
    context = "\n".join(parts)
    return context[:MODEL_CONTEXT_CHARS]


def _default_model(db: Session) -> ModelConfig | None:
    """取默认对话模型：优先激活中的配置。"""
    return (
        db.query(ModelConfig)
        .filter(ModelConfig.is_active == True)  # noqa: E712
        .order_by(ModelConfig.created_at.desc())
        .first()
    )


def _parse_model_questions(text: str) -> list[str]:
    """从模型输出解析问题列表：优先 JSON 数组，失败时逐行提取问句。"""
    text = (text or "").strip()
    # 去掉 ```json ``` 代码块围栏
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    out: list[str] = []
    start, end = text.find("["), text.rfind("]")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            if isinstance(data, list):
                for item in data:
                    q = _norm(str(item))
                    if QUESTION_MIN_LEN <= len(q) <= QUESTION_MAX_LEN:
                        out.append(q)
        except json.JSONDecodeError:
            out = []
    if not out:
        # 兜底：逐行提取以问号结尾的一句话问题（容忍编号 / 破折号列表）
        for line in text.splitlines():
            line = _norm(line).strip("-*·、 　")
            line = line.lstrip("0123456789.．、)）：: ")
            if (
                QUESTION_MIN_LEN <= len(line) <= QUESTION_MAX_LEN
                and (line.endswith("？") or line.endswith("?"))
            ):
                out.append(line)
    # 去重
    seen: set[str] = set()
    deduped: list[str] = []
    for q in out:
        key = q.lower()
        if key not in seen:
            seen.add(key)
            deduped.append(q)
    return deduped[:MAX_MODEL_QUESTIONS]


def _history_text(history: list[str] | None) -> str:
    """拼接最近对话上下文：每条截断、总量受限。"""
    if not history:
        return ""
    lines = [line.strip()[:220] for line in history if (line or "").strip()]
    text = "\n".join(lines[-MODEL_HISTORY_TURNS:])
    return text[:MODEL_HISTORY_CHARS]


async def _call_model(
    db: Session,
    kb: KnowledgeBase | None,
    n: int,
    *,
    history: list[str] | None = None,
) -> list[str]:
    """调用默认模型生成问题；kb=None 时基于最近对话上下文。任何失败返回空列表。"""
    model_cfg = _default_model(db)
    if model_cfg is None:
        logger.warning("[suggest] model 来源无可用模型配置，回退规则生成")
        return []
    base_url = (model_cfg.base_url or "").rstrip("/")
    if not base_url:
        logger.warning("[suggest] 模型 %s 未配置 base_url，回退规则生成", model_cfg.name)
        return []
    if kb is not None:
        prompt = _MODEL_PROMPT.format(n=n, context=_kb_context(db, kb))
    else:
        prompt = _MODEL_PROMPT_CTX.format(n=n, context=_history_text(history))
    payload = {
        "model": model_cfg.model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": 800,
        "stream": False,
    }
    headers = {"Authorization": f"Bearer {model_cfg.api_key or ''}"}
    try:
        async with httpx.AsyncClient(timeout=MODEL_TIMEOUT) as client:
            resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
        if resp.status_code != 200:
            logger.warning("[suggest] 模型生成失败 HTTP %s，回退规则生成", resp.status_code)
            return []
        message = resp.json()["choices"][0].get("message") or {}
        # 思考型模型（如 qwen3.8）可能把输出放在 reasoning_content 而 content 为空
        content = (
            message.get("content")
            or message.get("reasoning_content")
            or message.get("reasoning")
            or ""
        )
        if not message.get("content") and content:
            logger.info("[suggest] 模型 content 为空，已回退使用 reasoning_content")
        parsed = _parse_model_questions(content)
        if not parsed:
            logger.warning(
                "[suggest] 模型输出解析为空，原文前 200 字：%s", (content or "")[:200]
            )
        return parsed
    except Exception as exc:  # 网络/解析等任何异常都回退规则生成
        logger.warning("[suggest] 模型生成异常 %s: %s，回退规则生成",
                       type(exc).__name__, exc)
        return []


async def generate_by_model(
    db: Session,
    kb: KnowledgeBase | None,
    *,
    limit: int,
    history: list[str] | None = None,
    cache_key: str | None = None,
) -> list[dict]:
    """模型来源：优先读缓存（10 分钟），未命中才调模型；输出统一 items 结构。

    cache_key：绑定了知识库用 kb.id；基于对话上下文时由调用方传会话级 key
    （如 session:<id>），不传则不缓存（每次实时生成）。
    """
    cached = _model_cache.get(cache_key) if cache_key else None
    now = time.monotonic()
    questions: list[str] = []
    if cached and now - cached[0] < MODEL_CACHE_TTL:
        questions = list(cached[1])
    else:
        questions = await _call_model(
            db, kb, n=min(MAX_MODEL_QUESTIONS, max(limit * 3, 10)), history=history
        )
        if questions and cache_key:
            _model_cache[cache_key] = (now, list(questions))
    if not questions:
        return []
    random.shuffle(questions)
    return [
        {"question": q, "source": "model"}
        for q in questions[: max(1, min(MAX_POOL, limit))]
    ]
