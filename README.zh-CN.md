<img src="frontend/public/logo.png" width="72" alt="Weftrix" />

## Weftrix 智能体平台

<p align="center">
  <strong>简体中文</strong> · <a href="README.md">English</a>
</p>

基于 DeepSeek Harness（DSH）的自托管通用智能体平台。

[**🚀 快速开始**](#快速开始) · [**🧩 核心能力**](#核心能力) · [**📖 功能详解**](#功能详解) · [**🏗 架构**](#架构) · [**🧪 测试**](#测试与验收)

![Version](https://img.shields.io/badge/version-v0.1.1-blue)

如果 Weftrix 对你有帮助，欢迎点击右上角 **Star** 支持项目。

Weftrix 把 DSH Agent 从开发实验带入团队生产：在官方 DSH Runtime、Skills、Tools 与 MCP 生态之上，提供可部署的工作区、企业知识库、身份与权限、后台管理、审计治理与文件交付。

> **一句话：** DSH 负责运行 Agent，Weftrix 负责把 Agent 变成可部署、可管理的产品。

本仓库包含 Weftrix 的自托管版本：Vue 3 工作区、FastAPI 后端与 DSH 运行时适配层。

## 快速开始

已安装 Docker Desktop（或 Docker Engine + Docker Compose v2）时：

```bash
docker compose up --build
```

启动后访问：

```
http://localhost:8080/
```

默认管理员账号 `admin / admin123`，首次登录后可在设置中修改密码与模型配置。

默认使用内置 SQLite（数据卷 `aiops-data` 持久化），开箱即用；需要多人并发或外部数据库运维时，可按[使用 MySQL](#使用-mysql可选)切换到 MySQL。

如需真实 DSH SDK 运行时：Docker 镜像已预装 **Node.js 24 + 全局 dsh CLI（`0.2.2-rc.5`）**，开箱可用；手动部署需先安装 Node.js 24+（dsh 要求 `>=24.9.0`），并执行 `npm i -g @deepseek-ai/dsh@0.2.2-rc.5`（见[安装步骤](#安装步骤手动--开发环境)）。未安装 SDK 时平台自动回退内置本地运行时，仍可完整体验。

## 为什么选择 Weftrix

运行一个 Agent Demo，和为一个团队运营 Agent 平台是完全不同的两件事。Weftrix 在 DSH 之外补齐产品与基础设施层，让你不必自己拼装认证、知识库、管理、治理与交付系统。

- **保持 DSH 原生。** 直接使用官方 DSH Runtime、Skills、Tools、MCP 集成与子 Agent 能力，而不是换一套割裂的私有运行时。
- **部署一个完整产品。** 工作区、管理后台、API、文档处理、检索与基础设施可以一起启动。
- **模型与数据自主可控。** 接入自己的模型服务，应用数据、知识库与运行时数据都留在自己的部署里。
- **既服务使用者，也服务管理员。** 员工有可用的工作区，管理员能管理账号、模型、知识、能力、配额与审计记录。
- **从单机走到团队无需推倒重来。** 同一套代码基础，从本地开发扩展到团队部署。

如果你只需要一个底层的 Agent Runtime，DSH 可能已经足够；当你需要把它变成面向真实用户的可部署产品时，选择 Weftrix。

## 核心能力

| 能力 | 可以做什么 |
| --- | --- |
| DSH 原生 Agent 运行时 | 规划、工具调用、Skills、子 Agent 与受控执行；支持 SDK 与本地双运行时。 |
| 多 Agent 协作 | 队长拆解任务、成员分工执行、任务链与汇总节点可视化，支持成员会话回放。 |
| 智能体工坊 | 一句话生成可运行智能体，自动匹配能力并完成配置，支持版本发布、API 调用与网页嵌入。 |
| 记忆与问题推荐 | 长期记忆自动提取、检索与隔离；对话输入框上方按知识库推荐引导问题。 |
| 企业知识与检索 | 文档 / 问答知识库，检索命中注入上下文，回答标注来源并在消息中展示引用。 |
| 文档与多模态 | 对话支持图片、附件，文档预览与解析，SSE 流式输出。 |
| 技能、工具与 MCP | 绑定技能到 Agent 预设，配置 MCP 客户端，并把平台自身能力暴露为 MCP Server。 |
| 自动化与治理 | 定时任务、运行轨迹回放、审计日志、RBAC 细粒度权限。 |
| 企业身份与管理 | 本地账号、LDAP / OIDC 单点登录、短信验证码登录、角色与权限管理。 |
| 模型与预设管理 | 多模型配置与连接测试，Preset 在线编排提示词、工具、技能与知识库。 |
| 内容与文件交付 | 报告、表格、代码等文件产出落在工作区，可预览、下载与回溯。 |

## 功能详解

以下按使用路径逐项说明，括号内为对应入口。

### 对话工作区

- **两种助手模式**：`Chat` 纯对话，运行时不向模型下发任何工具，从机制上保证只读；`Agent` 可规划并调用工具（文件、命令、SSH、知识库、插件、MCP）。识别到写任务时会提示切换模式，避免在 Chat 里白等。
- **三级权限预设**：`只读` / `工作区` / `完全访问`，运行时据此拦截写文件、执行命令等操作；SDK 运行时还会映射为 dsh 原生沙箱（read-only / workspace-write / danger-full-access）。
- **多模态输入**：文本、图片、附件（Word / Excel / PPT / PDF / 文本 / CSV / 压缩包等），附件自动解析后注入上下文，支持图文混排与继续追问。
- **逐轮开关**：思考模式（展示或隐藏推理过程）、联网搜索（按条开启，不开启不检索）、停止生成、模式切换后沿用上一条消息重跑。
- **流式与过程可视化**：SSE 实时推送回答、推理片段、工具调用与结果；工具卡片可展开查看参数与输出；`ask_user` 以交互卡片向用户追问（例如新文件如何命名）。
- **会话工作区**：每个会话可绑定独立目录，产物可在线浏览、预览、下载、删除；写入始终限制在会话工作区内。
- **会话管理**：历史搜索、重命名、归档与删除；长时间不活跃的会话可按策略自动归档。
- **多轮任务连续性**：每轮注入结构化任务上下文（目标、已完成、待办与最近工具结果），跨轮复用工具结果、避免重复调用；对天气、股价等时效信息按时间窗口重新检索。
- **问题推荐**：输入框上方展示引导问题，可在设置中开关；内容来源支持「根据知识库」规则生成或「根据模型」生成，每日条数 3–8，可换一批。

### Agent 运行时

- **双运行时**：本地运行时（平台内置 OpenAI function-calling 循环，首字快、逐字流式）与 SDK 运行时（驱动官方 dsh CLI，具备原生沙箱、技能体系与 AGENTS.md 上下文），在设置页一键切换，下一轮生效。
- **内置工具**：文件（`fs__list_files` / `read_file` / `write_file` / `mkdir` / `delete_file`）、Office（创建与修改 Word / Excel、创建 PPT、读取 docx/xlsx/pptx）、Shell（`shell__exec`）、SSH（`ssh__exec`）、用户追问（`ask_user`）。
- **工具装配**：按 Preset 启用的内置工具插件、第三方插件工具与 MCP 工具动态下发；SDK 运行时通过 MCP 桥接把平台工具注册进 dsh，两种运行时的工具语义保持一致。
- **上下文延续**：SDK 子进程按「会话 × 配置指纹」保活复用；进程重建后用平台侧历史补一段上下文，避免失忆；人设变化时不注入旧历史。
- **失败兜底**：SDK 冷启动超时或通道异常时自动回退本地运行时完成当轮回答，并给出提示，不中断对话。

### 智能体工坊

- **一句话生成**：描述需求即可生成智能体，支持上传 Word / PDF / 文本等参考文件；平台自动预判所需能力并匹配模型、MCP、插件、技能与知识库，生成前用一句话确认，生成中可随时取消，缺少能力时给出提示但不中断。
- **配置工作台**：对话式编辑配置，实时检测提示词与工具冲突，伴生沙箱可先试跑再保存；系统提示词支持一键全屏编辑。
- **发布与集成**：从当前配置创建版本快照，可选择版本回滚并设置灰度；对外提供 API 调用（Python / JavaScript / Java / Go 示例，支持流式开关）、网页嵌入、外观配置、限流与运行防护，调用统计含近 7 天趋势与 Token 明细。
- **体验页**：独立沉浸式对话页，助手与用户消息左右分列，推理过程实时流式展示，刷新后可恢复对话与思考记录。
- **运行权限**：可选只读 / 工作区写入 / 完全访问，并提供「允许联网搜索」开关；工作区模式下即可查询天气等实时信息。
- **预设来源**：工坊生成的预设带来源标签，可在预设页按「自带 / 工坊生成」筛选，对话页预设下拉默认不展示工坊预设。

### 多 Agent 协作

- **触发方式**：全局开关可设为「命令触发」（消息以 `/team` 或 `/agent-teams` 开头）或常开。
- **编排流程**：队长拆解目标 → 生成任务与依赖 → 成员并行执行 → 汇总；成员数量、并行度、任务数与超时均可配置。
- **质量门禁**：3 人及以上团队按「分析 → 实现 → 验证 → 审查 → 集成」五阶段编排，可用 `fast` 模式跳过规划模型以降低耗时。
- **可观测**：协作看板展示任务链、依赖图、成员状态与产出；每个成员会话可单独回放与追溯。
- **成员独立模型**：每个角色可选「继承团队模型 / 独立指定 / 智能路由」三种模式，不同成员可使用不同 Provider 与模型；旧版本配置默认继承团队模型，保持兼容。
- **智能路由**：按质量优先 / 速度优先 / 成本优先为任务动态选模，候选全部来自「模型配置」列表，不硬编码模型名；选择原因记录到执行详情。
- **故障切换**：可配置有序备用模型（支持跨 Provider）与重试次数、单次超时；连接失败、超时、限流、5xx、鉴权错误自动切换，已产生工具调用时不重跑，避免副作用重复执行。
- **开放能力**：0.1.1 的路由策略、故障切换、成员独立模型与预设绑定已同步到开放平台 API（`/api/agent-teams`）和 MCP 服务端（`agent_teams_status` / `agent_teams_plan` / `agent_teams_list_teams` / `agent_teams_team_detail`）。

### 知识与检索

- **自有知识库**：支持文档型与问答型两类。文档上传或网页导入后解析、切片、向量化（Weaviate）并入库；问答型直接维护问题—答案对，按问题语义召回。
- **解析与切分**：解析引擎可选自动 / 内置 / 深度解析（PyMuPDF），并支持按文件类型配置路由；切分支持按分隔符递归或固定长度，可设置块大小、重叠与分隔符优先级；可开启多模态，用视觉模型为文档内图片生成描述一并入库。
- **第三方知识库**：可同时保存多个 RAGFlow / Dify / WeKnora 连接，各自配置地址、密钥、数据集、Top-K、相似度阈值与超时；预设通过数据集 id 精确绑定。
- **检索与引用**：Agent 通过 `kb_search` 检索命中片段；开启引用后回答要求标注来源，引用记录随消息展示并可回溯；检索过程写入运行轨迹。
- **可维护**：文档可重新解析（重建切片与向量索引）或删除；知识库级默认参数在上传时可覆盖，便于对比检索效果。

### 模型管理

- **多模型接入**：支持 DeepSeek 官方与账号路由，以及任意 OpenAI 兼容端点（DashScope、火山方舟、自建 vLLM 等），可配置 `provider` / `model` / `base_url` / `api_key` / `reasoning_effort` / `max_tokens`。
- **连接测试与激活**：保存前可测试连通性；激活项作为全局默认模型，会话与定时任务也可单独指定。
- **Auto 调度**：按请求内容自动选模——图片/视频意图路由到多模态模型，复杂推理路由到强推理模型，常规请求走快模型，全部不可用时回退激活项；调度原因会随运行返回。
- **用量统计**：按今日、区间、模型维度汇总 Token 消耗，工作区侧栏直接展示今日用量。

### Agent 预设（Preset）

- **一个预设 = 一套行为**：系统提示词 + 场景模式（standard / aiops / creator / plugin / coding）+ 可用的 MCP 服务器、插件、技能。
- **知识库与引用**：可绑定一个知识库数据集并决定是否要求标注来源；未绑定时 `kb_search` 直接拒绝检索，避免误答。
- **生效范围**：全局激活一个默认预设，会话可覆盖；定时任务与多 Agent 成员也可指定预设。

### 技能与插件

- **技能（Skill）**：只承载「怎么做」的指令文本（触发条件、步骤、输出要求），可手工创建或上传 zip 技能包；停用后即使仍被绑定也不注入。与插件不同，技能在 Chat / Agent 两种模式下都生效。
- **插件（Plugin）**：分为提示词型（追加指令）与工具型（声明式 HTTP 工具，调用时以 `plugin__<key>__<tool>` 命名）；来源包括平台内置、自研、上传与插件市场安装。
- **平台内置插件**：平台信息、平台配置、平台运维、多 Agent 协作、知识库、联网搜索、Chat/Agent 模式识别等。
- **UI 扩展**：插件可声明前端路由与设置页签，由平台聚合成导航；dsh Web GUI 也可由平台托管，用于渲染 dsh 客户端扩展。

### MCP 集成

- **MCP 客户端**：支持 `stdio`（command / args / env / cwd）与 `streamable-http`（url / headers）两种传输，可设置工具调用超时与启动失败策略；保存后自动生成 dsh patch，下一轮对话热加载，无需重启。
- **工具聚合**：可实时连接单台或全部服务器列出工具清单，单台失败不影响其他服务器。
- **MCP 服务端**：平台自身以 streamable-http 暴露 30 个只读工具（详见[MCP 服务端](#mcp-服务端)）；支持令牌鉴权，工具列表按令牌权限自动裁剪。

### 自动化

- **定时任务**：支持每天固定时刻、按间隔、单次执行三种调度，可设有效期；任务可绑定模型、预设与技能，执行结果保留最近一次状态、结果与会话，可随时暂停或恢复。
- **后台维护**：会话归档、记忆提取、审计落库均在后台异步执行，不阻塞对话。

### 身份与权限

- **登录方式**：本地账号密码、LDAP、OIDC 单点登录、手机验证码（阿里云 / 华为云 / 自定义 Webhook / 本地调试四种通道）。
- **RBAC**：角色 + 权限码 + 路由映射，覆盖 8 个模块、35 项权限；每个业务接口都必须显式授权，未授权即拒绝。
- **个人访问令牌**：用户可在个人中心自助创建，权限为自身权限的子集，支持有效期与随时撤销；令牌用于调用开放平台 API 与 MCP 服务端，实际权限 = 账号权限 ∩ 令牌范围。

#### 权限模型

| 概念 | 说明 |
| --- | --- |
| 权限码 | `<模块>.<动作>`，动作分为 `read`（查看）与 `manage`（管理：新增 / 修改 / 删除 / 执行） |
| 资源级授权 | `<模块>.<动作>:<资源 ID>`，用于把授权精确到单个 Agent 预设或自有知识库 |
| 角色 | 权限码的集合；用户可绑定多个角色，最终权限取所有角色的**并集** |
| 超级管理员 | 内置角色，持有通配权限 `*`，不受任何权限校验限制且不可修改 |
| 管理隐含查看 | 预设、技能、知识库的 `manage` 同时具备该模块的查看能力（含资源级授权） |

资源级授权目前支持 `presets.read/manage:<preset_id>` 与 `knowledge_base.read/manage:<kb_id>`：列表接口只返回授权范围内的资源，按资源 ID 访问时校验归属，新建资源仍要求模块级 `manage` 权限。

#### 校验规则

| 场景 | 规则 |
| --- | --- |
| 读取接口（GET / HEAD / OPTIONS） | 校验对应模块的 `.read` |
| 写入接口（POST / PUT / DELETE） | 校验对应模块的 `.manage` |
| `/api` 下未登记策略的接口 | 按最小权限原则直接拒绝（403），避免新增接口漏配导致越权 |
| 公开端点 | 登录与验证码、健康检查、API 文档、带 Bridge-Token 的内部桥接 |
| 个人访问令牌 | 实际权限 = 账号权限 ∩ 令牌范围，令牌只能声明本人已拥有的权限 |
| 未登录 / 令牌失效 | 401 |
| 已登录但权限不足 | 403，并提示缺少的权限码 |

权限目录（`GET /api/rbac/permissions`）与资源可选项（`GET /api/rbac/resources`）由后端统一提供，前端角色编辑器据此渲染勾选项。

#### 权限清单

| 模块 | 权限码 | 能力说明 |
| --- | --- | --- |
| 会话与对话 | `sessions.read` / `sessions.manage` | 会话列表、历史消息与归档；重命名、归档、删除会话 |
| | `chat.run` / `chat.agent` | 创建会话、发送消息、执行工具与查看运行流；使用 Agent 模式 |
| | `files.read` | 访问会话上传的图片、PDF 等附件 |
| 运行与用量 | `traces.read` / `usage.read` | 运行轨迹与调用链；Token 用量与成本统计 |
| | `workspace.read` / `workspace.manage` | 工作区目录与预览；切换工作区、上传与删除文件 |
| 定时任务 | `schedules.read` / `schedules.manage` | 查看任务与执行结果；创建、编辑、暂停、运行、删除任务 |
| 模型与预设 | `models.read` / `models.manage` | 查看模型配置；新增、修改、删除与激活模型 |
| | `presets.read` / `presets.manage` | 查看 / 管理 Agent 预设，可细化到指定预设 |
| | `skills.read` / `skills.manage` | 查看 / 管理技能，并在预设中绑定 |
| 记忆 | `memory.read` / `memory.manage` | 查看个人长期记忆；新增、删除记忆条目与配置 |
| | `memory.admin` / `memory.team` | 修改平台级记忆策略、审核归档他人记忆；读写团队共享记忆 |
| 能力集成 | `mcp.read` / `mcp.manage` | 查看 / 管理 MCP 客户端与服务端配置 |
| | `plugins.read` / `plugins.manage` | 查看 / 安装、启停、测试与删除插件，含运行时与 dsh 升级 |
| | `agent_teams.read` / `agent_teams.manage` | 查看多 Agent 协作状态；开启协作并配置团队角色 |
| | `knowledge_base.read` / `knowledge_base.manage` | 第三方与自有知识库，可细化到指定知识库 |
| 安全与权限 | `ldap.manage` / `oidc.manage` / `sms.manage` | LDAP 目录、OIDC 单点登录、短信通道配置 |
| | `rbac.manage` | 角色、用户授权与权限清单管理 |
| | `audit.read` | 全平台功能使用与访问审计记录 |
| 平台能力 | `openapi.read` | 平台 OpenAPI 能力目录 |

#### 内置角色

| 角色 | 默认权限 | 说明 |
| --- | --- | --- |
| 超级管理员 | `*` | 全部权限，不可删除、不可修改 |
| 运维人员 | 会话与对话、附件、轨迹 / 用量 / 工作区、记忆、模型 / 预设 / 技能查看、MCP / 插件查看、接口目录、审计查看 | 日常运维；可编辑但不可改名或删除 |
| 只读访客 | 会话查看、附件、轨迹 / 用量 / 工作区、记忆、模型 / 预设 / 技能查看、MCP / 插件查看 | 只读访问；可编辑但不可改名或删除 |

升级已有部署时，平台启动会自动为内置角色补齐新增模块的只读基线权限，避免升级后原有用户被突然拒绝；自定义角色与资源级授权不受影响。

### 可观测与治理

- **运行轨迹**：记录模型调用、工具调用、检索、协作等事件，支持按类型过滤与时间线回放，便于定位「为什么这么答」。
- **审计日志**：HTTP 中间件异步采集模块、动作、结果、耗时、IP 与 UA，支持按用户、模块过滤检索。
- **长期记忆与 Memory Center**：按用户沉淀偏好、事实与指令，支持对话自动提取与手动维护，按个人 / Agent 专属 / 团队共享三种作用域隔离；每轮注入条数可配置。Memory Center 提供记忆概览、检索调试、记忆审核与版本历史，关闭后平台行为与无记忆版本一致。
- **健康检查**：`/api/health` 返回运行状态、SDK 可用性与运行模式，可直接接入监控探针。

### 平台管理

- **运行时设置**：本地 / SDK 运行时切换，展示 dsh 版本、组件可用性与能力矩阵。
- **dsh 升级**：查看当前 dsh CLI / SDK / 运行时版本并执行升级，升级后自动失效版本缓存。
- **联网搜索**：优先使用 dsh 内置搜索（按模型路由选择服务端搜索或 Search API），不可用时回退到平台自建搜索引擎配置。
- **开放平台**：接口目录、Swagger 文档与 OpenAPI 规范（见[开放平台 API](#开放平台-api)），配合个人访问令牌即可集成。
- **数据与备份**：SQLite / MySQL 二选一，知识库文件、附件、工作区与 dsh 数据均落在持久化目录或数据卷，备份卷即可迁移。

## 界面预览

以下截图均来自真实运行环境。

### 登录控制台

左侧一句话讲清定位——「让智能成为基础设施」，中间实时展示运行时拓扑（模型、工具、沙箱、工作区），右侧支持账号密码、手机验证码与 LDAP 登录。

![登录控制台](docs/images/screenshots/01-login.png)

### 对话工作台

顶部随时切换工作区、模式与模型；左栏聚合会话历史、运行轨迹、定时任务、多 Agent 协作、系统审计与今日 Token 用量；回复中直接展示工具执行过程与产物卡片。

![对话工作台](docs/images/screenshots/02-chat-workspace.png)

### 图片生成

对话中直接描述需求（如「帮我生成一张海边的图片」），即可生成图片并在消息内嵌展示，支持图文混排与继续追问，无需跳转其他工具。

![图片生成](docs/images/screenshots/03-image-generation.png)

### 产物预览

对话生成的 Word / Excel / PPT 可在内置预览器中直接查看，例如这份按月生成的工作报告，涵盖核心结论与研发进展明细。

![产物预览](docs/images/screenshots/04-artifact-preview.png)

### 智能体工坊 · 一键生成

用一句话描述需求，平台自动匹配模型、MCP、插件、技能与知识库并生成可运行智能体；支持上传参考文件、生成前确认与生成中取消。

![智能体工坊](docs/images/screenshots/08-agent-studio.png)

### 智能体自动生成

生成过程中实时展示「解析需求 → 匹配能力 → 生成配置 → 校验配置」四个阶段，可随时取消；能力与配置由平台自动完成，并保留人工调整入口。

![智能体自动生成](docs/images/screenshots/11-agent-generation.png)

### 智能体创建成功

生成完成后展示智能体名称、来源与能力标签，可直接进入体验、发布与集成或前往「我的智能体」管理。

![智能体创建成功](docs/images/screenshots/12-agent-created.png)

### 智能体发布与集成

生成后的智能体可创建版本、灰度发布，并通过 API 或网页嵌入对外提供服务；页面内提供多语言调用示例、密钥管理、限流与运行防护、调用统计。

![智能体发布与集成](docs/images/screenshots/09-agent-publish.png)

### 问题推荐

在「设置 → 智能体设置 → 问题推荐」中可按知识库或模型生成引导问题，配置每日推荐条数，并在对话输入框上方展示。

![问题推荐](docs/images/screenshots/10-question-suggestions.png)

### 开放平台 API

「设置 → 开放平台 API」把平台全部 REST 接口按模块汇总（当前 **221 个接口 / 30 个模块**，随版本自动增长），支持按路径搜索、复制 cURL 与跳转在线接口文档。

| 入口 | 地址 | 说明 |
| --- | --- | --- |
| 能力目录 | `GET /api/openapi/catalog` | 按模块返回方法、路径、说明与鉴权要求 |
| Swagger UI | `http://<服务器IP>:<端口>/docs` | 在线调试全部接口 |
| OpenAPI 规范 | `http://<服务器IP>:<端口>/openapi.json` | 导入 Postman 或生成 SDK |

除 `/api/auth/login`、`/api/health` 外，接口均需 `Authorization: Bearer <token>`；令牌在「个人中心 → 访问令牌」创建，可限定权限范围与有效期。

![开放平台 API](docs/images/screenshots/05-openapi.png)

### MCP 服务端

平台同时是标准 MCP Server（streamable-http），默认地址 `http://<服务器IP>:<端口>/platform/mcp`，内置 **30 个只读工具**；Claude Desktop、Cursor 等客户端粘贴 JSON 即可接入，「设置 → MCP 服务端」可开关令牌鉴权并一键连接自测。

| 分组 | 工具 |
| --- | --- |
| 平台状态 | `platform_info`、`platform_health` |
| 会话与轨迹 | `list_sessions`、`get_session_messages`、`search_messages`、`list_traces` |
| 预设与模型 | `list_presets`、`list_model_configs` |
| 用量 | `usage_summary` |
| 多 Agent 协作 | `agent_teams_status`、`agent_teams_list_teams`、`agent_teams_team_detail`、`agent_teams_plan` |
| 知识库 | `kb_status`、`kb_search`、`kb_list_datasets`、`list_own_knowledge_bases`、`list_kb_documents` |
| MCP 客户端 | `list_mcp_servers`、`list_mcp_tools` |
| 插件与工作区 | `list_plugins`、`list_workspace_files`、`read_workspace_file` |
| 审计与账号 | `list_audit_logs`、`list_users`、`list_roles`、`list_memories` |
| 联网与识别 | `web_search`、`web_search_status`、`chat_mode_guard` |

多 Agent 协作相关工具已同步 0.1.1 能力：`agent_teams_status` 返回任务级路由策略、模型故障切换配置与成员独立模型/预设，`agent_teams_plan` 返回成员预计模型与 `preset_id`，团队列表与详情返回队长模型、路由策略、故障切换状态与成员级切换轨迹。

客户端配置示例（未开启鉴权时可省略 `headers`）：

```json
{
  "mcpServers": {
    "weftrix": {
      "type": "streamable-http",
      "url": "http://<服务器IP>:<端口>/platform/mcp",
      "headers": { "Authorization": "Bearer <访问令牌>" }
    }
  }
}
```

> MCP 只暴露查询类能力，写操作仍需在页面内由具备对应权限的账号完成；开启鉴权后支持 `Authorization: Bearer`、`X-MCP-Token`、`?token=` 三种令牌传递方式，工具列表按令牌权限自动裁剪。

![MCP 服务端](docs/images/screenshots/06-mcp-server.png)

## 运行时模式

Agent 模式由平台运行时驱动，可在 **设置 → 平台配置 → 运行时** 中切换，下一轮对话生效。

| 模式 | 特点 | 适用场景 |
| --- | --- | --- |
| 本地运行时（默认） | 平台内置 Agent 循环：首字更快、逐字流式输出；不支持 dsh 技能与原生沙箱。 | 日常对话与快速验证 |
| SDK 运行时 | 能力最完整：内置沙箱、技能体系与 AGENTS.md 上下文；单轮耗时较长，整段返回。 | 需要 dsh 原生能力、技能与沙箱 |

> 本地运行时不需要安装 dsh；SDK 运行时需要系统 Node.js 24+（dsh 要求 `>=24.9.0`）与全局 dsh CLI，Docker 镜像已内置，手动部署见[安装步骤](#安装步骤手动--开发环境)。

## 架构

```mermaid
flowchart LR
    U[Web 工作区] --> G[FastAPI 后端]
    G --> R[DSH 运行时门面]
    R --> S[SDK 运行时 dsh CLI]
    R --> L[本地运行时]
    S --> M[MCP 桥接 / 内置工具]
    L --> M
    G --> DB[(SQLite / MySQL)]
    G --> P[平台 MCP Server]
```

- **前端**：Vue 3 + TypeScript + Vite + Element Plus，只经 REST + SSE 调用后端，不直连 dsh。
- **后端**：FastAPI + SQLAlchemy，独占 DSH 运行时、MCP 管理、轨迹与权限持久化。
- **运行时门面**：对上暴露与官方 SDK 一致的接口，对下按设置选择 SDK 或本地运行时。
- **MCP**：客户端配置自动渲染为 dsh patch；`/platform/mcp` 同时把平台能力暴露为 MCP Server。

## 部署与运维

### 环境要求

| 组件 | 要求 | 说明 |
| --- | --- | --- |
| Python | 3.11+ | 后端运行 |
| 模型 API | 至少一个 | OpenAI 兼容接口即可 |
| Node.js | 24+ | SDK 运行时与前端构建需要（dsh 要求 `>=24.9.0`）；Docker 镜像已内置，手动部署需自行安装 |
| Docker | Engine + Compose v2 | 一键部署必需（脚本会自动检测） |

### dsh 兼容版本

平台默认兼容并已联调验证的组合如下（pip 依赖会自动安装 SDK 与内置 CLI；全局 dsh CLI 由 Docker 镜像预装，手动部署需按安装步骤执行 `npm i -g`）：

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| dsh CLI | `0.2.2-rc.5` / `0.2.2-rc.2` | Docker 镜像内置全局 npm 版 `0.2.2-rc.5`（PATH 优先），同时保留 pip 内置 `0.2.2-rc.2` 兜底；手动部署执行 `npm i -g @deepseek-ai/dsh@0.2.2-rc.5` |
| deepseek-harness SDK | `0.2.2rc2` | `requirements.txt` 最低要求 `>=0.2.1rc2`，默认验证版本为 `0.2.2rc2` |
| deepseek-harness-runtime-bin | `0.2.2rc2` | 由 SDK 依赖自动带入，需与 SDK 版本保持一致 |

> dsh 内置联网搜索需要 CLI `>= 0.2.2-rc.5`。Docker 镜像已内置 `0.2.2-rc.5`，默认可用；手动部署请按安装步骤升级全局 dsh。

> ⚠️ 当前 dsh 与 dsh SDK 均为**预发布（rc）版本，处于测试阶段**：接口与行为仍可能调整，不建议直接用于关键生产环境。升级前请先在测试环境验证，并同时锁定 SDK 与 runtime-bin 的版本（见下方锁版本命令）；本地运行时不受该版本约束。

### 一键部署（Docker Compose，服务器推荐）

`deploy/deploy.sh` 自动完成：代码同步 → 生成 `.env`（随机密钥 / 管理员密码）→ 端口占用自动顺延 → 构建镜像 → 启动后端 / 前端 / Weaviate → 健康检查 → 登录与运行时自检。镜像内已预装 **Node.js 24、dsh CLI 与 SDK**，本地运行时与 SDK 运行时共用同一镜像，切换只需要改参数，宿主机无需安装 npm / Node。

```bash
# 默认：本地运行时，Web 端口 8080（被占用时自动顺延）
sudo bash deploy/deploy.sh

# SDK 运行时（镜像已内置 Node.js + dsh CLI，宿主机无需 npm / Node）
sudo bash deploy/deploy.sh --runtime sdk

# 指定部署目录与端口
sudo bash deploy/deploy.sh --dir /data/local/weftrix --web-port 8082 --runtime sdk
```

| 参数 | 说明 | 默认值 |
| --- | --- | --- |
| `--runtime local\|sdk\|auto` | 运行时模式（会写入数据库，立即生效） | `local` |
| `--dir PATH` | 部署目录，源码会同步到这里 | `/data/local/weftrix` |
| `--web-port PORT` | Web 对外端口 | `8080` |
| `--backend-port PORT` | 后端对外端口 | `8000` |
| `--admin-user NAME` | 初始管理员账号 | `admin` |
| `--admin-password PASS` | 初始管理员密码 | 随机 16 位 |
| `--mysql` | 使用 MySQL 替代内置 SQLite | 关闭 |
| `--no-build` | 跳过镜像构建，仅启动 | 关闭 |

执行结束会打印访问地址、管理员账号密码与 dsh 组件版本。重复执行是安全的：`.env` 里的密钥与密码会保留，数据卷 `weftrix_aiops-data` 不会丢失；未显式传 `--runtime` 时沿用上次部署的模式。

常用运维命令（在部署目录下执行）：

```bash
docker compose ps                     # 容器状态
docker compose logs -f backend        # 后端日志
docker compose restart backend        # 重启后端
docker compose down                   # 停止（保留数据）
bash deploy/deploy.sh --runtime sdk   # 切换运行时并重新部署
```

### 安装步骤（手动 / 开发环境）

下面就是安装脚本，按运行时模式二选一，命令可直接复制执行。两种模式的差别只有一步：**要不要装 dsh**。

#### 方式一：本地运行时（不需要 dsh，最快跑通）

本地运行时是平台内置的 Agent 循环（OpenAI function calling + 平台工具注册表），不依赖 dsh、SDK、Node。

```bash
# 1. 后端依赖
cd backend
python -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. 启动后端（http://127.0.0.1:8000）
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. 新终端启动前端（http://localhost:5173）
cd frontend
npm install
npm run dev
```

启动后：`admin / admin123` 登录 → 设置 → 模型配置填入可用模型 → 设置 → 平台配置 → 运行时选 **本地运行时**。

> `requirements.txt` 默认会连带安装 dsh SDK，但本地运行时不会加载它，装了不影响使用。
> 想彻底不装，可把 `requirements.txt` 里 `deepseek-harness-sdk` 一行删掉再安装；运行时检测不到 SDK 会自动回退本地运行时，并在启动日志里提示。

#### 方式二：SDK 运行时（需 Node.js + 全局 dsh CLI）

SDK 运行时驱动官方 dsh CLI，需要 **Node.js 24+**（dsh `0.2.2-rc.5` 要求 `>=24.9.0`）与全局安装的 `@deepseek-ai/dsh`；下面的脚本会依次装好 Node、dsh 与后端依赖。Docker 镜像已内置这些组件，只有手动部署才需要执行。默认兼容组合为 **dsh CLI `0.2.2-rc.5`（npm 全局）+ SDK `0.2.2rc2`**（均为预发布、测试阶段版本，见上文「dsh 兼容版本」）：

| 组件 / pip 包 | 作用 |
| --- | --- |
| Node.js 24+ | dsh CLI 运行环境，SDK 运行时必需（dsh 要求 `>=24.9.0`） |
| `@deepseek-ai/dsh`（npm 全局） | dsh 命令行本体，SDK 运行时、插件市场与在线升级使用 |
| `deepseek-harness-sdk` | Python SDK：会话、事件流、patch 注入 |
| `deepseek-harness-runtime-bin` | pip 内置 CLI 与 node_modules，作为 npm 版缺失时的兜底 |

```bash
# 1. 安装 Node.js 24+（已安装可跳过）
# Ubuntu / Debian
curl -fsSL https://deb.nodesource.com/setup_24.x | sudo bash -
sudo apt-get install -y nodejs
# macOS: brew install node@24
# Windows: 安装 Node.js 24 LTS（https://nodejs.org/）

# 2. 安装全局 dsh CLI（锁定已验证版本）
sudo npm i -g @deepseek-ai/dsh@0.2.2-rc.5

# 3. 后端依赖（自动安装 SDK 与内置 CLI）
cd backend
python -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 4. 验证（node 与 dsh 均应输出版本号，dsh 为 0.2.2-rc.5）
node --version && dsh --version
python -c "import importlib.metadata as m; print(m.version('deepseek-harness-sdk'), m.version('deepseek-harness-runtime-bin'))"

# 5. 启动后端、前端（同上）
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> 设置页「平台能力配置」会显示 `dsh CLI / Python SDK / Node.js` 三项状态；任一项缺失时 SDK 运行时不可用，按上面步骤补齐后重启后端即可。

默认就是本地运行时，无需额外操作；需要 dsh 原生能力时，在 设置 → 平台配置 → 运行时 切到 **SDK 运行时**。首次对话会启动 dsh，冷启动比本地运行时慢，属正常现象。

生产环境建议锁定版本，避免 `>=` 自动升级到未验证的版本：

```bash
sudo npm i -g @deepseek-ai/dsh@0.2.2-rc.5
pip install "deepseek-harness-sdk==0.2.2rc2" "deepseek-harness-runtime-bin==0.2.2rc2"
```

排障要点：

- 设置 → 平台配置 → 平台能力配置会显示 `dsh CLI / Python SDK / Node.js` 三项状态；出现「Node.js 未安装」或「SDK 运行时不可用」时，按方式二安装 Node.js 24+ 与全局 dsh 后重启后端；Docker 部署请去掉 `--no-build` 重新构建镜像（镜像已内置这些组件）。
- 设置 → 平台配置 → 运行时会显示 `sdk_available`（是否安装）与 `sdk_usable`（是否可用）；`sdk_usable=false` 说明最近一次启动失败，处于冷却期，切回一次 SDK 即可重试。
- SDK 启动失败时平台会自动回退本地运行时完成当轮回答，不会中断对话。
- dsh 的 `DSH_HOME`（profiles / patches）默认在 `data/dsh_home`，可通过 `AIOPS_DSH_HOME` 覆盖。

### 常用入口

| 入口 | 默认地址 | 用途 |
| --- | --- | --- |
| 工作区 | http://localhost:5173/chat | 对话、附件、多 Agent 协作 |
| 会话历史 | http://localhost:5173/history | 会话检索与归档 |
| 运行轨迹 | http://localhost:5173/traces | 实时轨迹与回放 |
| 协作看板 | http://localhost:5173/agent-teams | 团队运行记录与成员会话 |
| 定时任务 | http://localhost:5173/scheduled-tasks | 周期任务与执行结果 |
| 系统审计 | http://localhost:5173/audit | 操作审计记录 |

### 配置项

后端配置全部支持 `AIOPS_` 前缀环境变量覆盖：

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `AIOPS_DATA_DIR` | 数据根目录 | `data/` |
| `AIOPS_DATABASE_URL` | 数据库连接串（SQLite / MySQL） | `sqlite:///data/aiops.db` |
| `AIOPS_DSH_HOME` | dsh 运行时 home（patches / profiles） | `data/dsh_home` |
| `AIOPS_WORKSPACE` | Agent 工作区根目录 | 项目根目录 |
| `AIOPS_DSH_RUNTIME_MODE` | `sdk` / `local` / `auto` | `local` |
| `AIOPS_ADMIN_USER` | 初始管理员账号 | `admin` |
| `AIOPS_ADMIN_PASSWORD` | 初始管理员密码 | `admin123` |
| `AIOPS_SECRET_KEY` | JWT 签名密钥，生产必须覆盖 | 开发密钥 |

### 使用 MySQL（可选）

默认是 SQLite，零配置即可运行。需要多人并发写入、集中备份或统一数据库运维时，可切换到 MySQL 8.0+（下面两种方式任选其一）。

> 旧版命令 `docker-compose` 同样适用，把下文 `docker compose` 换成 `docker-compose` 即可。

#### 方式一：Docker Compose 一键启用

```bash
# 首次启动：构建镜像、创建 mysql-data 卷并自动建库（aiops）
docker compose -f docker-compose.yml -f docker-compose.mysql.yml up -d --build
```

自定义密码（可选，生产环境建议修改，写入同目录 `.env`）：

```dotenv
MYSQL_PASSWORD=change-me
MYSQL_ROOT_PASSWORD=change-root-me
```

- 覆盖文件会把容器内连接串设为 `mysql+pymysql://aiops:<密码>@mysql:3306/aiops?charset=utf8mb4`；
- 数据持久化在 `mysql-data` 卷，`down -v` 会连同数据库一起删除；
- 不加 `-f docker-compose.mysql.yml` 时仍是 SQLite，即最小启动方式。

#### 方式二：接入已有 MySQL（本地 / 云数据库）

1）建库与账号（字符集必须为 utf8mb4）：

```sql
CREATE DATABASE aiops CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'aiops'@'%' IDENTIFIED BY '你的密码';
GRANT ALL PRIVILEGES ON aiops.* TO 'aiops'@'%';
FLUSH PRIVILEGES;
```

2）用环境变量覆盖连接串并启动后端：

```bash
export AIOPS_DATABASE_URL='mysql+pymysql://aiops:你的密码@127.0.0.1:3306/aiops?charset=utf8mb4'
cd backend && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Windows PowerShell：

```powershell
$env:AIOPS_DATABASE_URL='mysql+pymysql://aiops:你的密码@127.0.0.1:3306/aiops?charset=utf8mb4'
cd backend; python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

#### 启动时自动完成

- 自动建表（`create_all`），并对旧库幂等补齐新增字段与索引；
- 初始化管理员、角色与默认 Preset；
- 连接池开启 `pool_pre_ping` 与 `pool_recycle=3600`，避免 MySQL 空闲连接被服务端断开。

#### 验证

```bash
curl http://127.0.0.1:8000/api/health   # {"status":"ok",...}
```

浏览器打开工作区（Docker 部署为 http://localhost:8080/，本地开发为 http://localhost:5173/），用 `admin / admin123` 登录并新建会话即可。

#### 注意事项

- 仅支持 MySQL 8.0+；密码含 `@ : / ?` 等字符时需 URL 编码；
- `cryptography` 已包含在 `backend/requirements.txt`，用于 MySQL 8 的 `caching_sha2_password` 认证；
- 从 SQLite 切换不会自动搬迁历史数据（新库为全新实例）；需要保留数据时，请在旧实例导出业务数据（API / 脚本）后再导入；
- 切回 SQLite 只需恢复 `AIOPS_DATABASE_URL` 默认值并重启。

## 仓库结构

| 路径 | 组件 |
| --- | --- |
| `frontend/` | Vue 3 工作区（对话、设置、轨迹、协作看板） |
| `backend/` | FastAPI API、DSH 运行时适配、MCP 桥接与持久化 |
| `backend/app/mcp_server/` | 平台自身 MCP Server |
| `deploy/` | Kubernetes 部署清单 |
| `scripts/` | 冒烟与运维脚本 |
| `docs/` | 设计与改造文档 |
| `data/` | 运行时数据（数据库、dsh home、工作区），不提交仓库 |

## 测试与验收

```bash
# 后端
cd backend && python -m pytest -q

# 前端
cd frontend && npm run typecheck && npx eslint src
cd frontend && npx vitest run
```

## 贡献与支持

欢迎提交问题与改进建议。反馈时请附上可复现步骤、预期结果与实际结果；涉及运行时的问题，请说明使用的是 SDK 还是本地运行时，并附上相关日志。

- 对话、知识库、协作等使用问题：请附会话或运行轨迹标识
- 部署与配置问题：请附环境变量、部署方式（Docker / 本地 / K8s）与版本号
- 安全相关问题：请勿公开敏感信息，单独联系维护者

### 关注公众号

扫码关注公众号「DevOps运维民工」，获取项目更新与使用交流。

![DevOps运维民工公众号](docs/images/screenshots/07-wechat-official-account.png)
