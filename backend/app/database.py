"""数据库引擎与会话管理。"""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .config import settings

_IS_SQLITE = settings.database_url.startswith("sqlite")

engine = create_engine(
    settings.database_url,
    # check_same_thread 仅 SQLite 需要（SSE/后台任务会跨线程使用连接）
    connect_args=(
        {"check_same_thread": False, "timeout": 15} if _IS_SQLITE else {}
    ),
    pool_pre_ping=True,
    # MySQL 默认 wait_timeout 会把空闲连接断开，提前回收避免 "server has gone away"
    pool_recycle=3600 if not _IS_SQLITE else -1,
    # 多 Agent 并发（多个成员同时流式落库）会瞬时占用多条连接，
    # 默认 5 + 10 容易在长时间任务中耗尽并拖垮整轮执行
    pool_size=10,
    max_overflow=20,
    pool_timeout=30,
)

if _IS_SQLITE:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record) -> None:  # pragma: no cover - 依赖真实连接
        """WAL + busy_timeout：降低并发写入互相阻塞，避免连接被长时间占用。"""
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _ensure_column(table: str, column: str, ddl: str) -> None:
    """轻量迁移：列不存在时 ALTER TABLE 补齐（幂等，兼容 SQLite/MySQL/PostgreSQL）。"""
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            if column not in {row[1] for row in rows}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))
            return
        # MySQL / PostgreSQL：从 information_schema 读取现有列
        if engine.dialect.name in ("mysql", "mariadb"):
            sql = (
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = DATABASE() AND table_name = :t"
            )
        else:
            sql = (
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = :t"
            )
        rows = conn.execute(text(sql), {"t": table}).fetchall()
        if column not in {row[0] for row in rows}:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))


def _ensure_unique_index(table: str, index: str, columns: str) -> None:
    """幂等创建唯一索引（用于记忆内容哈希去重）。"""
    dialect = engine.dialect.name
    with engine.begin() as conn:
        if dialect == "sqlite":
            conn.execute(
                text(f"CREATE UNIQUE INDEX IF NOT EXISTS {index} ON {table} ({columns})")
            )
            return
        if dialect in ("mysql", "mariadb"):
            sql = (
                "SELECT 1 FROM information_schema.statistics "
                "WHERE table_schema = DATABASE() AND table_name = :t AND index_name = :i"
            )
        else:
            sql = (
                "SELECT 1 FROM pg_indexes "
                "WHERE schemaname = current_schema() AND tablename = :t AND indexname = :i"
            )
        exists = conn.execute(text(sql), {"t": table, "i": index}).first()
        if not exists:
            conn.execute(text(f"CREATE UNIQUE INDEX {index} ON {table} ({columns})"))


def _ensure_index(table: str, index: str, columns: str) -> None:
    """轻量迁移：索引不存在时创建（MySQL 不支持 CREATE INDEX IF NOT EXISTS）。"""
    dialect = engine.dialect.name
    with engine.begin() as conn:
        if dialect == "sqlite":
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS {index} ON {table} ({columns})"))
            return
        if dialect in ("mysql", "mariadb"):
            sql = (
                "SELECT 1 FROM information_schema.statistics "
                "WHERE table_schema = DATABASE() AND table_name = :t AND index_name = :i"
            )
        else:
            sql = (
                "SELECT 1 FROM pg_indexes "
                "WHERE schemaname = current_schema() AND tablename = :t AND indexname = :i"
            )
        exists = conn.execute(text(sql), {"t": table, "i": index}).first()
        if not exists:
            conn.execute(text(f"CREATE INDEX {index} ON {table} ({columns})"))


def _migrate_legacy_memory() -> None:
    """把旧记忆数据补齐四类字段/哈希，并处理历史重复数据。

    旧数据没有 memory_type/status/content_hash：这里按 category 映射类型，
    统一置为 active；对 (user_id, 内容哈希) 重复的旧数据保留最新一条，
    其余归档并记录 merged_into，随后再建立唯一索引。
    """
    import hashlib
    import re

    from .models import MemoryItem

    def _hash(text: str) -> str:
        norm = re.sub(r"[\s\W_]+", "", (text or "").lower())
        return hashlib.sha256(norm.encode("utf-8")).hexdigest()

    type_map = {"preference": "user", "instruction": "procedural", "fact": "semantic"}
    with SessionLocal() as db:
        rows = db.query(MemoryItem).order_by(MemoryItem.created_at).all()
        if not rows:
            return
        keep: dict[tuple[str, str], MemoryItem] = {}
        changed = False
        for row in rows:
            if not (row.memory_type or "").strip():
                row.memory_type = type_map.get(row.category or "fact", "semantic")
                changed = True
            if not (row.status or "").strip():
                row.status = "active"
                changed = True
            if not (row.scope or "").strip():
                row.scope = "user"
                changed = True
            if not row.content_hash:
                row.content_hash = _hash(row.content)
                changed = True
            key = (row.user_id or "", row.content_hash)
            if key in keep:
                # 历史重复：保留较新的一条，其余归档，避免唯一索引创建失败
                row.status = "archived"
                row.merged_into = keep[key].id
                row.content_hash = None
                changed = True
                continue
            keep[key] = row
        if changed:
            db.commit()


def _migrate_legacy_third_party_kb() -> None:
    """把历史单例第三方知识库配置迁移为一条「第三方知识库」记录。

    旧版本的 ``knowledge_base_config`` 只支持一套连接；新版改为多条记录
    （预设绑定 ``tp:<id>``）。迁移后清空单例的数据集选择，保证幂等、
    不会在用户删除卡片后又凭空恢复旧连接。
    """
    from sqlalchemy import func

    from .models import KnowledgeBaseConfig, Preset, ThirdPartyKnowledgeBase

    with SessionLocal() as db:
        legacy = db.get(KnowledgeBaseConfig, "default")
        if legacy is None or not (legacy.dataset_id or "").strip():
            return
        if db.query(func.count(ThirdPartyKnowledgeBase.id)).scalar():
            return

        dataset_id = legacy.dataset_id.strip()
        row = ThirdPartyKnowledgeBase(
            name=(legacy.dataset_name or "").strip() or "第三方知识库",
            enabled=legacy.enabled,
            provider=legacy.provider or "auto",
            base_url=legacy.base_url or "",
            api_key=legacy.api_key or "",
            dataset_id=dataset_id,
            dataset_name=legacy.dataset_name or "",
            top_k=legacy.top_k,
            score_threshold=legacy.score_threshold,
            timeout_s=legacy.timeout_s,
        )
        db.add(row)
        db.flush()
        # 旧预设绑定的是裸 dataset_id，统一转换为 tp:<记录 id>
        for preset in db.query(Preset).filter(Preset.kb_dataset_id == dataset_id).all():
            preset.kb_dataset_id = f"tp:{row.id}"
            preset.kb_dataset_name = row.name
        legacy.dataset_id = ""
        legacy.dataset_name = ""
        db.commit()


def init_db() -> None:
    from . import models  # noqa: F401 确保模型已注册

    models.Base.metadata.create_all(bind=engine)

    # 兼容旧库：新增字段按需补齐（create_all 不会修改既有表结构）
    _ensure_column("users", "auth_source", "auth_source VARCHAR(16) NOT NULL DEFAULT 'local'")
    _ensure_column("users", "display_name", "display_name VARCHAR(128) DEFAULT ''")
    _ensure_column("users", "phone", "phone VARCHAR(32)")
    _ensure_column("users", "mail", "mail VARCHAR(256) DEFAULT ''")
    _ensure_column("users", "department", "department VARCHAR(256) DEFAULT ''")
    _ensure_column("users", "ldap_dn", "ldap_dn VARCHAR(512) DEFAULT ''")
    _ensure_column("users", "last_synced_at", "last_synced_at DATETIME")
    _ensure_column("chat_sessions", "user_id", "user_id VARCHAR(64)")
    _ensure_column("chat_sessions", "workspace_dir", "workspace_dir VARCHAR(512)")
    _ensure_column("chat_sessions", "pinned", "pinned BOOLEAN NOT NULL DEFAULT 0")
    _ensure_column("chat_sessions", "archived", "archived BOOLEAN NOT NULL DEFAULT 0")
    _ensure_column("chat_sessions", "archived_at", "archived_at DATETIME")
    _ensure_column("presets", "mode", "mode VARCHAR(16) DEFAULT 'general'")
    _ensure_column("presets", "mcp_server_ids", "mcp_server_ids JSON")
    _ensure_column("presets", "plugin_ids", "plugin_ids JSON")
    _ensure_column("presets", "skill_ids", "skill_ids JSON")
    # 技能包上传相关列（存量库幂等补齐）
    _ensure_column("skills", "source", "source VARCHAR(16) NOT NULL DEFAULT 'manual'")
    _ensure_column("skills", "package_name", "package_name VARCHAR(255)")
    _ensure_column("skills", "files", "files JSON")
    _ensure_column("skills", "author", "author VARCHAR(64) NOT NULL DEFAULT ''")
    _ensure_column("presets", "kb_dataset_id", "kb_dataset_id VARCHAR(128)")
    _ensure_column("presets", "kb_dataset_name", "kb_dataset_name VARCHAR(256)")
    _ensure_column("presets", "citation_enabled", "citation_enabled BOOLEAN NOT NULL DEFAULT 1")
    _ensure_column("presets", "model_config_id", "model_config_id VARCHAR(32)")
    # 版本快照/灰度生成的内部预设（不在预设列表展示）
    _ensure_column("presets", "hidden", "hidden BOOLEAN NOT NULL DEFAULT 0")
    # 预设来源：default=平台/手动创建，studio=智能体工坊自动生成
    _ensure_column("presets", "origin", "origin VARCHAR(16) NOT NULL DEFAULT 'default'")
    # 存量智能体对应的预设按发布记录回填来源，避免历史数据仍显示为默认预设
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE presets SET origin = 'studio' "
                "WHERE origin = 'default' AND id IN "
                "(SELECT preset_id FROM agent_deployments)"
            )
        )
    # 对外智能体：限流与版本/灰度配置（存量库幂等补齐）
    _ensure_column(
        "agent_deployments",
        "rate_limit_per_minute",
        "rate_limit_per_minute INTEGER NOT NULL DEFAULT 0",
    )
    # 历史对外智能体默认放开工作区写入，保证文档生成等能力可用；高危操作仍被拦截
    _ensure_column(
        "agent_deployments",
        "access_mode",
        "access_mode VARCHAR(16) NOT NULL DEFAULT 'workspace'",
    )
    # 联网搜索 / 终端出网开关：默认关闭，存量智能体行为不变
    _ensure_column(
        "agent_deployments",
        "web_search",
        "web_search BOOLEAN NOT NULL DEFAULT 0",
    )
    _ensure_column("agent_deployments", "current_version_id", "current_version_id VARCHAR(32)")
    _ensure_column("agent_deployments", "canary_version_id", "canary_version_id VARCHAR(32)")
    _ensure_column(
        "agent_deployments", "canary_percent", "canary_percent INTEGER NOT NULL DEFAULT 0"
    )
    # 调用日志：token 用量与问题摘要（按天钻取/成本视图）
    _ensure_column("agent_call_logs", "tokens", "tokens INTEGER NOT NULL DEFAULT 0")
    _ensure_column("agent_call_logs", "question", "question VARCHAR(500) DEFAULT ''")
    # 满意度反馈的点踩原因
    _ensure_column("agent_feedback", "reason", "reason VARCHAR(200) DEFAULT ''")
    # 对话问题推荐（存量库幂等补齐）
    _ensure_column("presets", "suggest_enabled", "suggest_enabled BOOLEAN NOT NULL DEFAULT 0")
    _ensure_column(
        "suggest_question_settings", "source", "source VARCHAR(16) NOT NULL DEFAULT 'kb'"
    )
    # 插件贡献的前端 UI 声明（routes / settingsTabs），旧库幂等补齐
    _ensure_column("plugins", "ui", "ui JSON")
    _ensure_column("oidc_config", "logout_url", "logout_url VARCHAR(512) DEFAULT ''")
    _ensure_column(
        "oidc_config",
        "login_button_text",
        "login_button_text VARCHAR(64) DEFAULT '一键单点登录'",
    )
    _ensure_column("messages", "duration_ms", "duration_ms INTEGER")
    _ensure_column("messages", "prompt_tokens", "prompt_tokens INTEGER")
    _ensure_column("messages", "completion_tokens", "completion_tokens INTEGER")
    _ensure_column("messages", "total_tokens", "total_tokens INTEGER")
    # 自有知识库：知识库类型（文档/问答）、嵌入模型与文档向量索引状态
    _ensure_column("knowledge_bases", "kb_type", "kb_type VARCHAR(16) NOT NULL DEFAULT 'document'")
    _ensure_column("knowledge_bases", "embedding_model_id", "embedding_model_id VARCHAR(32) DEFAULT ''")
    _ensure_column("knowledge_bases", "embedding_model", "embedding_model VARCHAR(128) DEFAULT ''")
    # 分块设置与解析引擎（知识库默认值）
    _ensure_column("knowledge_bases", "chunk_size", "chunk_size INTEGER NOT NULL DEFAULT 600")
    _ensure_column("knowledge_bases", "chunk_overlap", "chunk_overlap INTEGER NOT NULL DEFAULT 80")
    _ensure_column(
        "knowledge_bases", "chunk_strategy", "chunk_strategy VARCHAR(16) NOT NULL DEFAULT 'auto'"
    )
    _ensure_column("knowledge_bases", "separators", "separators JSON")
    _ensure_column(
        "knowledge_bases", "parser_engine", "parser_engine VARCHAR(16) NOT NULL DEFAULT 'auto'"
    )
    _ensure_column("knowledge_bases", "parser_engine_rules", "parser_engine_rules JSON")
    # 多模态图像处理配置
    _ensure_column(
        "knowledge_bases", "enable_multimodal", "enable_multimodal BOOLEAN NOT NULL DEFAULT 0"
    )
    _ensure_column("knowledge_bases", "vlm_model_id", "vlm_model_id VARCHAR(32) DEFAULT ''")
    _ensure_column("knowledge_bases", "vlm_model", "vlm_model VARCHAR(128) DEFAULT ''")
    _ensure_column("knowledge_documents", "vector_status", "vector_status VARCHAR(16) DEFAULT ''")
    _ensure_column("knowledge_documents", "vector_error", "vector_error VARCHAR(512) DEFAULT ''")
    # 文档入库时实际使用的分块与解析设置
    _ensure_column("knowledge_documents", "chunk_size", "chunk_size INTEGER NOT NULL DEFAULT 600")
    _ensure_column(
        "knowledge_documents", "chunk_overlap", "chunk_overlap INTEGER NOT NULL DEFAULT 80"
    )
    _ensure_column(
        "knowledge_documents",
        "chunk_strategy",
        "chunk_strategy VARCHAR(16) NOT NULL DEFAULT 'auto'",
    )
    _ensure_column("knowledge_documents", "separators", "separators JSON")
    _ensure_column(
        "knowledge_documents",
        "parser_engine",
        "parser_engine VARCHAR(16) NOT NULL DEFAULT 'auto'",
    )
    _ensure_column("knowledge_documents", "image_count", "image_count INTEGER NOT NULL DEFAULT 0")
    # 多 Agent 协作：质量门禁开关（存量库幂等补齐）
    _ensure_column(
        "agent_team_config", "quality_gate", "quality_gate BOOLEAN NOT NULL DEFAULT 1"
    )
    # 多 Agent 协作：任务级路由策略与模型故障切换（0.1.1 新增，存量库幂等补齐）
    _ensure_column(
        "agent_team_config",
        "routing_strategy",
        "routing_strategy VARCHAR(16) NOT NULL DEFAULT 'quality'",
    )
    _ensure_column(
        "agent_team_config", "failover_enabled", "failover_enabled BOOLEAN NOT NULL DEFAULT 0"
    )
    _ensure_column("agent_team_config", "failover_model_ids", "failover_model_ids JSON")
    _ensure_column(
        "agent_team_config", "failover_retries", "failover_retries INTEGER NOT NULL DEFAULT 1"
    )
    _ensure_column(
        "agent_team_config", "failover_timeout_s", "failover_timeout_s INTEGER NOT NULL DEFAULT 0"
    )
    # ---------------- Memory Center：平台策略扩展字段 ----------------
    _ensure_column("memory_settings", "auto_extract_mode", "auto_extract_mode VARCHAR(16) NOT NULL DEFAULT 'hybrid'")
    _ensure_column("memory_settings", "auto_organize", "auto_organize BOOLEAN NOT NULL DEFAULT 1")
    _ensure_column("memory_settings", "review_policy", "review_policy VARCHAR(16) NOT NULL DEFAULT 'low_confidence'")
    _ensure_column("memory_settings", "review_threshold", "review_threshold FLOAT NOT NULL DEFAULT 0.6")
    _ensure_column("memory_settings", "retrieval_mode", "retrieval_mode VARCHAR(16) NOT NULL DEFAULT 'hybrid'")
    _ensure_column("memory_settings", "token_budget", "token_budget INTEGER NOT NULL DEFAULT 800")
    _ensure_column("memory_settings", "max_recall", "max_recall INTEGER NOT NULL DEFAULT 12")
    _ensure_column("memory_settings", "score_threshold", "score_threshold FLOAT NOT NULL DEFAULT 0.15")
    _ensure_column("memory_settings", "permission_scope", "permission_scope VARCHAR(16) NOT NULL DEFAULT 'private'")
    _ensure_column("memory_settings", "lifecycle_days", "lifecycle_days INTEGER NOT NULL DEFAULT 180")
    _ensure_column("memory_settings", "extraction_model_id", "extraction_model_id VARCHAR(32) NOT NULL DEFAULT ''")
    _ensure_column("memory_settings", "embedding_model_id", "embedding_model_id VARCHAR(32) NOT NULL DEFAULT ''")
    # ---------------- Memory Center：记忆条目扩展字段 ----------------
    _ensure_column("memory_items", "memory_type", "memory_type VARCHAR(16) NOT NULL DEFAULT 'semantic'")
    _ensure_column("memory_items", "status", "status VARCHAR(16) NOT NULL DEFAULT 'active'")
    _ensure_column("memory_items", "scope", "scope VARCHAR(16) NOT NULL DEFAULT 'user'")
    _ensure_column("memory_items", "agent_id", "agent_id VARCHAR(32)")
    _ensure_column("memory_items", "team_id", "team_id VARCHAR(32)")
    _ensure_column("memory_items", "importance", "importance FLOAT NOT NULL DEFAULT 0.5")
    _ensure_column("memory_items", "confidence", "confidence FLOAT NOT NULL DEFAULT 0.8")
    _ensure_column("memory_items", "explicit", "explicit BOOLEAN NOT NULL DEFAULT 1")
    _ensure_column("memory_items", "content_hash", "content_hash VARCHAR(64)")
    _ensure_column("memory_items", "embedding", "embedding TEXT")
    _ensure_column("memory_items", "embedding_model", "embedding_model VARCHAR(128) NOT NULL DEFAULT ''")
    _ensure_column("memory_items", "valid_until", "valid_until DATETIME")
    _ensure_column("memory_items", "last_used_at", "last_used_at DATETIME")
    _ensure_column("memory_items", "archived_at", "archived_at DATETIME")
    _ensure_column("memory_items", "conflict_with", "conflict_with VARCHAR(32)")
    _ensure_column("memory_items", "merged_into", "merged_into VARCHAR(32)")
    _ensure_column("memory_items", "review_note", "review_note VARCHAR(500) DEFAULT ''")
    _ensure_column("memory_items", "source_ref", "source_ref VARCHAR(64) NOT NULL DEFAULT ''")
    # 历史数据补齐后再建唯一索引，避免旧重复数据导致启动失败
    _migrate_legacy_memory()
    for _idx, _cols in (
        ("ix_memory_items_memory_type", "memory_type"),
        ("ix_memory_items_status", "status"),
        ("ix_memory_items_scope", "scope"),
        ("ix_memory_items_agent_id", "agent_id"),
        ("ix_memory_items_team_id", "team_id"),
        ("ix_memory_items_content_hash", "content_hash"),
    ):
        _ensure_index("memory_items", _idx, _cols)
    _ensure_unique_index("memory_items", "ux_memory_items_user_hash", "user_id, content_hash")
    _ensure_index("memory_retrieval_logs", "ix_memory_retrieval_logs_user_id", "user_id")
    _ensure_index("memory_retrieval_logs", "ix_memory_retrieval_logs_created_at", "created_at")
    _ensure_index("memory_item_versions", "ix_memory_item_versions_item_id", "item_id")
    _ensure_column("memory_extraction_jobs", "team_id", "team_id VARCHAR(32)")
    _ensure_index("memory_extraction_jobs", "ix_memory_extraction_jobs_status", "status")
    _ensure_index("chat_sessions", "ix_chat_sessions_user_id", "user_id")
    # 手机验证码登录按手机号检索账号
    _ensure_index("users", "ix_users_phone", "phone")
    # 历史单例第三方知识库配置 → 多条第三方知识库记录
    _migrate_legacy_third_party_kb()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
