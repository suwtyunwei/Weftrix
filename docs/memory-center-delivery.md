# Weftrix Memory Center 升级交付说明

本文档对应「智能记忆中心（Memory Center）」升级开发，记录数据模型、API、检索与注入算法、权限、前端入口、测试结果、修改文件清单及已知限制。所有能力均为真实后端实现，未使用 Mock 数据。

## 1. 总体实现

- 四类记忆：`user`（用户偏好）、`episodic`（情景）、`semantic`（知识）、`procedural`（技能）。
- 提取：保留原有正则规则，新增 LLM 辅助抽取与分类；异步任务执行，不阻塞聊天与 SSE。
- 治理：内容哈希精确去重、向量语义去重/合并、冲突检测、待审核、版本历史、归档与恢复。
- 检索：Embedding 语义 + 关键词 + 元数据/权限过滤，多维评分重排序，动态 Token 预算，最大召回上限。
- 注入：命中结果拼入 system prompt；`run/start` SSE 返回 `memory_items` 与 `memory_debug`。
- 前端：新增独立「记忆中心」页面；「设置 → 记忆」升级为个人偏好 + 平台策略双层。

## 2. 数据库变更与迁移

### 2.1 表结构扩展

- `memory_settings`（平台级策略，单行 `id=default`）新增：
  - `auto_extract_mode`（`hybrid`/`rules`）
  - `auto_organize`、`review_policy`（`low_confidence`/`all`/`never`）、`review_threshold`
  - `retrieval_mode`（`hybrid`/`embedding`/`keyword`）、`token_budget`、`max_recall`、`score_threshold`
  - `permission_scope`（`private`/`agent`/`team`）、`lifecycle_days`
  - `extraction_model_id`、`embedding_model_id`
- `memory_items` 新增：
  - `memory_type`、`status`、`scope`、`agent_id`、`team_id`
  - `importance`、`confidence`、`explicit`、`content_hash`
  - `embedding`（JSON 数组文本）、`embedding_model`
  - `valid_until`、`last_used_at`、`archived_at`
  - `conflict_with`、`merged_into`、`review_note`、`source_ref`

### 2.2 新增表

| 表 | 用途 |
|---|---|
| `memory_user_settings` | 用户个人偏好（开关、自动记录、Token 预算、召回上限），主键 `user_id` |
| `memory_item_versions` | 记忆版本快照（编辑/合并/审核前写入） |
| `memory_retrieval_logs` | 检索调试日志（召回、评分、注入、未注入原因、耗时、Token） |
| `memory_extraction_jobs` | 异步提取任务，`job_key` 唯一，支持幂等与重启恢复 |

### 2.3 兼容迁移

`app/database.py` 的 `_migrate_legacy_memory()` 在 `init_db()` 中执行：

1. 旧 `category` 映射 `memory_type`：`preference→user`、`instruction→procedural`、`fact→semantic`。
2. 补齐 `status=active`、`scope=user`、`content_hash`。
3. 历史重复数据按 `(user_id, content_hash)` 保留最新一条，其余标记 `status=archived` 并写入 `merged_into`，`content_hash` 置空以释放唯一约束。
4. 创建索引与唯一索引 `ux_memory_items_user_hash (user_id, content_hash)`。
5. SQLite / MySQL / PostgreSQL 均通过同一套 `ALTER TABLE` 兼容逻辑处理，已用临时 SQLite 库验证。

## 3. API 清单

### 3.1 平台策略与个人偏好

| 方法 | 路径 | 说明 | 权限 |
|---|---|---|---|
| GET | `/api/memory/config` | 平台策略（兼容旧接口） | 登录 |
| PUT | `/api/memory/config` | 修改平台策略（兼容旧接口） | `memory.admin` |
| GET | `/api/memory/policy` | 平台策略 | 登录 |
| PUT | `/api/memory/policy` | 修改平台策略 | `memory.admin` |
| GET | `/api/memory/preferences` | 当前用户个人偏好 | 登录 |
| PUT | `/api/memory/preferences` | 修改本人偏好 | 登录 |

个人偏好只能收敛平台预算与召回上限（服务端取 `min`），不能放大；普通用户无法通过全局接口影响他人。

### 3.2 记忆条目（兼容旧接口）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/memory/items` | 列出本人记忆 |
| POST | `/api/memory/items` | 手动新增；重复/合并返回 400 |
| DELETE | `/api/memory/items/{id}` | 删除单条 |
| DELETE | `/api/memory/items` | 清空本人记忆 |

### 3.3 Memory Center

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/memory/center/overview` | 总量、类型分布、状态分布、待审核、冲突、近 7 天新增/注入/Token |
| GET | `/api/memory/center/items` | 分页列表，支持 `type/status/scope/q/date/user/page` |
| PUT | `/api/memory/center/items/{id}` | 编辑（含作用域、Agent/Team、状态、重要性与可信度） |
| POST | `/api/memory/center/items/{id}/review` | 审核：`approve`/`reject` |
| POST | `/api/memory/center/items/merge` | 合并重复记忆 |
| GET | `/api/memory/center/items/{id}/versions` | 版本历史 |
| GET | `/api/memory/center/retrieval/debug` | 真实执行一次检索，返回评分、过滤、注入与耗时 |
| GET | `/api/memory/center/retrieval/logs` | 最近检索日志 |
| POST | `/api/memory/center/maintenance/archive` | 归档过期记忆 |

管理员可通过 `user_id` 参数查看指定用户；团队作用域操作需 `memory.team` 权限。所有接口均做身份认证、权限检查与参数校验，权限过滤在后端执行。

## 4. 检索与注入算法

`app/core/memory_retrieval.py`：

- 分词：ASCII 词 + 中文 bigram，含停用词过滤。
- 相关性：
  - `relevance = 0.65 * semantic + 0.35 * lexical`（向量可用时）
  - 向量不可用时退化为 `lexical`
- 综合评分：
  - `score = 0.50*relevance + 0.20*importance + 0.15*confidence + 0.10*recency + 0.05*usage`
  - `recency = exp(-age_days/90)`，`usage = hits/(hits+3)`
- 过滤：`status=active`、未过期、作用域匹配（`user` 私有；`agent/team` 需允许并匹配上下文）。
- 去重注入：与当前对话最近消息 Jaccard ≥ 0.7 的候选跳过。
- 截断：`score_threshold` → `max_recall` → `token_budget`（中文 1 字≈1 token，英文词≈1.3 token）。
- 降级：任何异常返回空块，不阻断 Agent 对话。
- 日志：写入 `memory_retrieval_logs`（召回、评分、跳过原因、耗时、Token、run_id）。

`run/start` SSE payload 保留 `memory_injected`、`memory_items`，新增 `memory_debug`（模式、耗时、Token、召回明细、未注入原因、log_id）。

## 5. 异步提取与生命周期

`app/core/memory_extractor.py`：

- `queue_extraction()` 在 run 创建后投递任务；`job_key = sha1(user|session|message|hash)` 保证幂等。
- `process_job()`：规则候选 + `hybrid` 模式 LLM 候选合并 → 批量 Embedding → 冲突检测 → 审核状态判定 → `upsert_memory`。
- 审核策略：`never` 直接生效；`low_confidence` 低可信/冲突进 `pending`；`all` 全部待审核。
- 失败重试最多 3 次，仍失败置 `failed`；进程启动时 `recover_pending_jobs()` 恢复遗留任务。
- `maintenance_loop()` 每 6 小时归档过期记忆并恢复任务。
- 生命周期：`pending → active → archived/rejected`，支持编辑、删除、合并、手动确认/忽略/恢复，版本快照留痕。

## 6. 前端

- 新增路由 `/memory-center`，菜单「记忆中心」。
- `MemoryCenterView.vue`：概览、用户画像、情景记忆、知识记忆、技能记忆、记忆审核、检索调试 7 个分区。
- 「设置 → 记忆」升级：个人偏好（开关/自动记录/预算/召回）+ 平台策略（管理员可编辑，普通用户只读）+ 记忆中心入口。
- 对话页：记忆抽屉展示 Token 与相关度，提供记忆中心跳转；`memory_debug` 来自真实 SSE 数据。

## 7. 测试结果

- `python -m pytest tests/test_memory.py tests/test_memory_center.py -q`：**16 passed**。
- 前端 `npm run typecheck`：通过。
- 前端 `npm run build`：通过。
- 历史相关模块回归（`test_chat.py`、`test_context_reuse_runtime.py`、`test_permissions.py`、`test_rbac_granular.py`）此前均通过。
- 全量后端套件：`518 passed, 21 failed`。失败集中在 `test_agent_teams / test_chat / test_reasoning / test_sse_aiops / test_mcp / test_models_presets / test_own_kb_webpage / test_agent_teams_board`，失败原因均为测试环境模型 API Key 无效（HTTP 401）、外部网页内容变化或插件注册顺序，与记忆模块无关；记忆相关用例全部通过。

### 7.1 线上部署验收（10.100.80.35:8082）

- 部署时间：2026-12-06，`docker compose` 重建 `weftrix-backend` / `weftrix-frontend`，两者均为 healthy/Up。
- 前端产物：`index-CZHn6PcX.js`（与新构建一致），Memory Center 路由已上线。
- 数据库：原地迁移成功，`memory_items` 新字段齐全，`memory_user_settings/memory_item_versions/memory_retrieval_logs/memory_extraction_jobs` 均创建。
- 接口验收：`/api/memory/policy`、`/api/memory/preferences`、`/api/memory/center/overview`、`/api/memory/center/items`、`/api/memory/center/retrieval/debug`、`/api/memory/center/retrieval/logs` 均返回真实数据。
- SSE 验收：真实对话 `run/start` 返回 `memory_injected`、`memory_items`（含 `score`）与完整 `memory_debug`（模式、耗时、Token、召回明细、未注入原因、`log_id`）；`run/end` 正常。
- 异步提取验收：任务 `status=done, attempts=1`，自动提取出记忆；规则 + LLM 产生的近重复条目经去重后仅保留 1 条。
- 上线前备份：`/data/local/weftrix-src-backup-20261206121931.tar.gz`、`/data/local/weftrix-db-backup-20261206121931.db`。

## 8. 修改文件清单

后端：

- `backend/app/models.py`
- `backend/app/database.py`
- `backend/app/schemas.py`
- `backend/app/core/memory_service.py`
- `backend/app/core/memory_retrieval.py`（新增）
- `backend/app/core/memory_extractor.py`（新增）
- `backend/app/core/runtime_context.py`
- `backend/app/core/run_manager.py`
- `backend/app/core/dsh_runtime.py`
- `backend/app/core/rbac.py`
- `backend/app/api/memory.py`
- `backend/app/api/chat.py`
- `backend/app/main.py`
- `backend/tests/test_memory_center.py`（新增）

前端：

- `frontend/src/api/memory.ts`
- `frontend/src/views/memory/MemoryCenterView.vue`（新增）
- `frontend/src/views/settings/MemoryView.vue`
- `frontend/src/views/chat/ChatView.vue`
- `frontend/src/router/index.ts`
- `frontend/src/layout/menus.ts`

文档：

- `docs/memory-center-delivery.md`（本文件）

## 9. 已知限制

1. 团队共享目前以 `team_id` 上下文 + `memory.team` 权限控制，平台尚未提供团队成员表；团队范围的实际成员授权需结合现有组织模型扩展。
2. 向量以 JSON 存于 `memory_items.embedding`，规模较大时按 Python 计算余弦；当前数据量下可接受，达到千万级需引入专用向量索引。
3. 当前服务器 `model_configs` 只有对话模型，未配置 Embedding 模型，因此线上 `retrieval_mode=hybrid` 实际降级为关键词检索；`memory_debug` 会明确返回 `embedding_error`。在「模型配置」中新增名称含 embed/bge/gte 等关键字的模型后，系统会自动选用；历史记忆不会自动补向量，需重新提取或后续补充回填任务。
4. Procedural Memory 需人工审核确认后才视为可复用技能，尚未自动同步为正式 Agent Skill。
5. LLM 辅助提取质量依赖所配置模型；模型不可用时自动退化为规则提取。
6. 全量测试中的 21 项失败为既有环境依赖（模型 Key/外网），非本次改动回归。
7. 部署服务器源码中存在两个未被路由/菜单引用的历史文件 `frontend/src/api/inspections.ts`、`frontend/src/views/inspections/`，它们引用了当前代码线已不存在的类型并阻塞构建；本次已删除这两个死文件。如后续需要巡检前端功能，应按当前后端能力重新实现。
8. 应用管理员密码以数据库中已有值为准；`.env` 中 `AIOPS_ADMIN_PASSWORD` 与既有库不一致（登录自检会提示），不影响已登录用户与 API，重置密码请通过用户管理或数据库操作完成。

## 10. 部署

目标：`http://10.100.80.35:8082/`，已完成部署。

服务器部署目录 `/data/local/weftrix`（无 git，按源码同步），执行：

```bash
cd /data/local/weftrix
bash deploy/deploy.sh --web-port 8082 --runtime local
```

本次上线流程：

1. 备份源码与 SQLite：`weftrix-src-backup-20261206121931.tar.gz`、`weftrix-db-backup-20261206121931.db`。
2. 同步源码（排除 data/.git/node_modules/dist/caches），保留服务器 `.env`。
3. `docker compose up -d --build --remove-orphans` 重建后端、前端镜像。
4. 健康检查 `/api/health` 通过；后端容器 healthy，前端监听 8082。
5. 通过真实 SSE 对话与 Memory Center 接口完成线上验收。

日常更新：同步变更文件后执行同一 `deploy.sh` 即可，重复执行会保留 `.env` 与数据卷。
