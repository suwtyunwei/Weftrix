// 与后端接口对应的共享类型定义

/** 会话 */
export interface ChatSession {
  id: string
  title: string
  created_at: string
  model_config_id: string | null
  preset_id: string | null
  /** 会话绑定的工作区目录（相对平台工作区根目录）；null 表示默认工作区 */
  workspace_dir?: string | null
  /** 是否置顶 */
  pinned?: boolean
  /** 是否已归档（归档后从侧边栏与历史列表隐藏） */
  archived?: boolean
  /** 归档时间 */
  archived_at?: string | null
}

/** 消息内容块（结构以后端为准，这里做宽松定义） */
export interface ContentBlock {
  type?: string
  text?: string
  url?: string
  name?: string
  mime_type?: string
  [key: string]: any
}

/** 助手提问弹窗的入参（agent 缺少必要信息时发起） */
export interface AskPayload {
  askId: string
  title?: string
  question: string
  placeholder?: string
  suggestions?: string[]
}

/** 聊天消息 */
export interface ChatMessage {
  id: string
  session_id: string
  role: 'user' | 'assistant' | 'system' | string
  content_blocks: ContentBlock[]
  created_at: string
  /** 助手回复耗时（毫秒），用户消息为空 */
  duration_ms?: number | null
  /** 本轮累计 token 用量，用户消息为空 */
  prompt_tokens?: number | null
  completion_tokens?: number | null
  total_tokens?: number | null
}

/** 发起一次运行后的返回值 */
export interface RunCreateResult {
  run_id: string
  session_id: string
}

/** SSE 流事件 */
export interface StreamEvent {
  seq: number
  event_type: string
  payload: any
}

/** 轨迹事件 */
export interface TraceEvent {
  id: number
  seq: number
  event_type: string
  payload: any
  created_at: string
}

/** 轨迹步骤（后端聚合后的展示结构） */
export interface TrajectoryStep {
  seq: number
  kind: string
  title: string
  status: string
  started_at: string
  duration_ms: number
  content: string
  content_truncated: boolean
  meta: Record<string, any>
}

/** 轨迹轮次：一次模型请求为一轮 */
export interface TrajectoryRound {
  index: number
  started_at: string
  ended_at: string
  duration_ms: number
  model: string
  tool_calls: number
  step_count: number
  steps: TrajectoryStep[]
}

/** 单次运行的轨迹概要 */
export interface RunSummary {
  run_id: string
  started_at: string
  ended_at: string
  duration_ms: number
  round_count: number
  tool_call_count: number
  step_count: number
  status: string
  model: string
  finish_reason: string
  input_preview: string
}

/** 单次运行的完整轨迹 */
export interface RunTrajectory extends RunSummary {
  session_id: string
  error_count: number
  image_count: number
  file_count: number
  rounds: TrajectoryRound[]
}

/** MCP 服务器配置 */
export interface McpServer {
  id: string
  name: string
  transport: 'stdio' | 'streamable-http'
  command: string | null
  args: string[] | null
  env: Record<string, string> | null
  url: string | null
  headers: Record<string, string> | null
  cwd?: string | null
  tool_call_timeout_ms?: number
  enabled: boolean
  created_at: string
}

/** MCP 已发现工具 */
export interface McpTool {
  server: string
  name: string
  full_name: string
  description: string
}

/** 平台 MCP Server 工具参数 */
export interface PlatformServerToolParam {
  name: string
  type: string
  required: boolean
  default: any
  description: string
}

/** 平台 MCP Server 工具 */
export interface PlatformServerTool {
  name: string
  description: string
  params: PlatformServerToolParam[]
}

/** 平台 MCP Server 鉴权配置 */
export interface PlatformMcpAuth {
  token_enabled: boolean
}

/** 平台 MCP Server 接入信息 */
export interface PlatformServerInfo {
  name: string
  transport: string
  url: string
  url_path: string
  auth: PlatformMcpAuth
  tools: PlatformServerTool[]
  tool_count: number
}

/** 平台 MCP Server 自测结果 */
export interface PlatformServerTestResult {
  ok: boolean
  latency_ms: number
  tool_count: number
  error: string | null
}

/** 模型配置 */
export interface ModelConfig {
  id: string
  name: string
  provider: string
  model: string
  base_url: string | null
  api_key: string | null
  reasoning_effort: string | null
  max_tokens: number | null
  is_active: boolean
}

/** 预设（Preset） */
export interface Preset {
  id: string
  name: string
  description: string | null
  system_prompt: string | null
  mode: 'standard' | 'aiops' | 'creator' | 'plugin' | 'coding'
  /** 该 Preset 启用的 MCP 服务器 id；null=不限制（继承全部已启用），[]=不启用 */
  mcp_server_ids: string[] | null
  /** 该 Preset 启用的插件 id；null=不限制（继承全部已启用），[]=不启用 */
  plugin_ids: string[] | null
  /** 绑定的技能 id；null / []=不绑定任何技能 */
  skill_ids: string[] | null
  /** 绑定的知识库（数据集）；null=未绑定，kb_search 不可用 */
  kb_dataset_id: string | null
  kb_dataset_name: string | null
  /** 输出来源引用：开启时回答标注知识库来源并展示引用 chip */
  citation_enabled: boolean
  /** 是否启用对话问题推荐（平台总开关也需开启才生效） */
  suggest_enabled: boolean
  /** 绑定的运行模型 id；null=跟随平台默认模型 */
  model_config_id: string | null
  /** 来源：default=平台/手动创建，studio=智能体工坊自动生成 */
  origin?: 'default' | 'studio'
  is_active: boolean
}

/** 技能：绑定到 Agent 预设后注入系统提示词的行为指令包 */
export interface Skill {
  id: string
  name: string
  description: string
  instruction: string
  enabled: boolean
  /** manual=页面手工创建，zip=上传技能包 */
  source: 'manual' | 'zip'
  /** 上传的技能包原始文件名 */
  package_name: string | null
  /** 技能包内文件清单（相对路径） */
  files: string[] | null
  /** 开发者：创建 / 上传技能的用户名；历史数据为空 */
  author?: string
  /** 绑定的 Agent（预设）数量 */
  bound_agent_count?: number
  created_at: string
  updated_at: string
}

/** 插件声明的工具 */
export interface PluginTool {
  name: string
  description: string
  parameters: Record<string, any>
  /** 平台内置能力标识（仅 source=builtin 使用，优先于 request） */
  capability?: string
  request: {
    method?: string
    url?: string
    headers?: Record<string, string>
    params?: Record<string, any>
    body?: any
    timeout?: number
  }
}

/** 插件来源分类：平台内置 / 插件市场 / 自研或第三方 */
export type PluginOrigin = 'builtin' | 'market' | 'local'

/** 插件 */
export interface Plugin {
  id: string
  key: string
  name: string
  version: string
  author: string
  description: string
  kind: 'prompt' | 'tool'
  system_prompt: string
  tools: PluginTool[]
  source: 'local' | 'upload' | 'cordis-market' | 'builtin'
  origin: PluginOrigin
  enabled: boolean
  installed_at: string
}

/** 插件自测结果 */
export interface PluginTestResult {
  ok: boolean
  kind: string
  prompt_preview: string
  tool_names: string[]
  result: string
  latency_ms: number
  error: string | null
}

/** 插件市场条目（来自 dsh-market 社区目录） */
export interface MarketPlugin {
  name: string
  title: string
  description: string
  homepage: string
  repository: string
  category: string
  category_title: string
  version: string
  published_at: string
  keywords: string[]
  installed?: boolean
  installed_version?: string
  /** 本地 link/file/workspace 安装时的原始 spec（用于展示本地源码路径） */
  installed_spec?: string
  local_source?: boolean
  /** 以下为 dsh 插件能力标识（已安装列表返回） */
  is_bundle?: boolean
  bundle_enabled?: boolean
  client_ui?: boolean
  client_platform?: string
  engines_dsh?: string
  required_dsh?: string
  /** 聊天能力：源码含 tools.register / ctx.agents 信号，命中则可在平台对话中生效 */
  chat_capable?: boolean
  chat_signals?: { tools?: boolean; agents?: boolean; prompt?: boolean }
  /** 是否已启用进平台聊天 profile（weftrix） */
  platform_enabled?: boolean
  /** 有效性判定：ready=本平台可用 / sdk=需切换SDK / gui=仅官方GUI / duplicate=与平台功能重复 */
  effectiveness?: MarketEffectiveness
}

/** 插件在当前平台的有效性判定 */
export interface MarketEffectiveness {
  level: 'ready' | 'sdk' | 'gui' | 'duplicate'
  label: string
  reason: string
}

/** 插件市场响应 */
export interface PluginMarketResult {
  total: number
  page: number
  page_size: number
  total_pages: number
  items: MarketPlugin[]
  categories: { key: string; title: string }[]
  source: string
  fetched_at: string
}

/** 市场插件安装结果 */
export interface MarketInstallResult {
  ok: boolean
  name: string
  version?: string
  installed: boolean
  output: string
  error: string | null
  latency_ms: number
  /** 版本兼容：需要豁免的包清单（兼容模式下会被自动授予） */
  incompatible?: boolean
  needs_exemption?: boolean
  exemptions?: MarketExemption[]
  exemptions_granted?: MarketExemption[]
  /** 市场插件变更后官方 Web GUI 的自动重启结果 */
  gui_restart?: {
    needed: boolean
    restarted: boolean
    error?: string | null
  }
  /** 安装/卸载后同步平台聊天 profile（weftrix）的结果 */
  platform_sync?: {
    synced: boolean
    chat_capable?: boolean
    chat_signals?: Record<string, boolean>
    profile?: string
    reason?: string
    error?: string | null
  }
}

/** 平台聊天 profile 声明式同步结果 */
export interface PlatformSyncResult {
  ok: boolean
  profile: string
  added: string[]
  removed: string[]
  errors: { name: string; error: string }[]
  enabled: string[]
}

/** dsh 版本豁免条目 */
export interface MarketExemption {
  package: string
  runtime?: string
  ok?: boolean
  output?: string
}

/** 官方 DSH Web GUI 状态 */
export interface DshWebGuiStatus {
  running: boolean
  starting: boolean
  port: number | null
  url: string
  pid: number | null
  started_at: number | null
  uptime_s: number
  error: string | null
  log_tail: string
  profile: string
  default_port: number
  dsh_home: string
  plugins: Record<string, string>
  bundles: string[]
}

/** DSH 升级组件（CLI / Python SDK） */
export interface DshUpgradeComponent {
  key: string
  title: string
  current: string
  latest: string
  has_update: boolean
  command: string
  error?: string | null
}

/** DSH 适配层能力项 */
export interface DshCapabilityFeature {
  key: string
  title: string
  description: string
  requires: string[]
  available: boolean
  missing: string[]
}

/** DSH 适配层快照 */
export interface DshCapabilities {
  runtime_mode: string
  profile: string
  versions: Record<string, string | null>
  components: Record<string, { title: string; available: boolean }>
  features: DshCapabilityFeature[]
}

/** DSH 回滚点组件 */
export interface DshRollbackComponent {
  key: string
  title: string
  current: string
  target: string
}

/** DSH 回滚点 */
export interface DshRollbackPoint {
  available: boolean
  created_at: number | null
  components: DshRollbackComponent[]
}

/** DSH 插件兼容性状态 */
export type DshCompatStatus = 'compatible' | 'incompatible' | 'undeclared' | 'unknown'

/** DSH 插件与目标版本的兼容性 */
export interface DshPluginCompat {
  name: string
  profile: string
  version: string
  required: string
  source: string
  status: DshCompatStatus
}

/** DSH 目标版本兼容性报告 */
export interface DshCompatibility {
  target: string
  ok: boolean
  plugins: DshPluginCompat[]
  incompatible: string[]
  checked_at: number
}

/** DSH 升级面板状态 */
export interface DshUpgradeStatus {
  components: DshUpgradeComponent[]
  capabilities: DshCapabilities
  compatibility: DshCompatibility
  rollback_compatibility: DshCompatibility | null
  rollback: DshRollbackPoint
  checked_at: number
  running: boolean
  ok: boolean | null
  action: 'upgrade' | 'rollback'
  stage: string
  error: string | null
  started_at: number | null
  finished_at: number | null
  restarted_web: boolean
  log_count: number
  log_tail: string[]
}

/** DSH 升级增量日志 */
export interface DshUpgradeLog {
  lines: string[]
  offset: number
  running: boolean
}

/** 运行时模式选项 */
export interface RuntimeModeOption {
  value: 'sdk' | 'local'
  label: string
  description: string
}

/** 运行时设置：当前生效模式、环境默认值与 SDK 可用性 */
export interface RuntimeSettingInfo {
  mode: string
  env_default: string
  sdk_available: boolean
  sdk_usable: boolean
  modes: RuntimeModeOption[]
}

/** 定时任务触发方式：周期（每天定点）/ 按间隔 / 单次 */
export type ScheduledTaskType = 'daily' | 'interval' | 'once'

/** 定时任务 */
export interface ScheduledTask {
  id: string
  name: string
  prompt: string
  model_config_id: string | null
  preset_id: string | null
  skill_ids: string[]
  schedule_type: ScheduledTaskType
  daily_time: string
  interval_minutes: number
  run_at: string | null
  valid_until: string | null
  enabled: boolean
  next_run_at: string | null
  last_run_at: string | null
  last_status: string
  last_result: string
  last_session_id: string | null
  created_by: string | null
  created_at: string
  updated_at: string
}

/** 定时任务编辑提交体 */
export interface ScheduledTaskInput {
  name: string
  prompt: string
  model_config_id?: string | null
  preset_id?: string | null
  skill_ids: string[]
  schedule_type: ScheduledTaskType
  daily_time: string
  interval_minutes: number
  run_at?: string | null
  valid_until?: string | null
  enabled: boolean
}

/** 定时任务立即执行结果 */
export interface ScheduledTaskRunResult {
  task_id: string
  session_id: string
  status: string
  result: string
}

/** Token 用量桶（按天 / 模型 / 会话聚合后共用） */
export interface UsageBucket {
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  calls: number
}

/** 每日用量 */
export interface UsageDay extends UsageBucket {
  date: string
}

/** 模型维度用量 */
export interface UsageModel extends UsageBucket {
  model: string
}

/** 会话维度用量 */
export interface UsageSession extends UsageBucket {
  session_id: string
  title: string
}

/** 用户维度用量（仅管理员可见） */
export interface UsageUser extends UsageBucket {
  user: string
}

/** 对外智能体维度用量（仅管理员可见） */
export interface UsageAgent extends UsageBucket {
  agent_id: string
  agent: string
}

/** 单次调用的用量明细 */
export interface UsageRecord extends UsageBucket {
  time: string
  model: string
  session_id: string
  session_title: string
  run_id: string
}

/** Token 用量统计总览 */
export interface UsageStats {
  updated_at: string
  range_days: number
  today: UsageDay
  total: UsageBucket
  by_day: UsageDay[]
  by_model: UsageModel[]
  by_session: UsageSession[]
  /** 管理员专用：按用户聚合的用量排行；普通用户接口不返回 */
  by_user?: UsageUser[]
  /** 管理员专用：对外发布智能体的用量排行；普通用户接口不返回 */
  by_agent?: UsageAgent[]
  /** 当前请求者是否管理员（决定前端是否展示用户排行） */
  is_admin?: boolean
  recent: UsageRecord[]
}

/** 工作区目录条目 */
export interface WorkspaceEntry {
  name: string
  path: string
  is_dir: boolean
  size: number
  modified_at: string
}

/** 工作区目录列表 */
export interface WorkspaceListing {
  root: string
  path: string
  items: WorkspaceEntry[]
  truncated: boolean
}

/** 工作区文件内容 */
export interface WorkspaceFile {
  path: string
  size: number
  truncated: boolean
  binary: boolean
  content: string
}

/** 工作区概要 */
export interface WorkspaceSummary {
  root: string
  file_count: number
  total_size: number
}

/** 工作区目录浏览项 */
export interface WorkspaceDirEntry {
  name: string
  path: string
}

/** 工作区目录浏览结果（支持本机任意目录） */
export interface WorkspaceDirs {
  path: string
  parent: string | null
  roots: WorkspaceDirEntry[]
  items: WorkspaceDirEntry[]
}

// ---------------------------------------------------------------- 知识库对接
export type KnowledgeBaseProvider = 'auto' | 'ragflow' | 'dify' | 'weknora'

export interface KnowledgeBaseConfig {
  enabled: boolean
  provider: KnowledgeBaseProvider
  base_url: string
  /** 读取时为掩码；保存时留空或回传掩码表示不修改 */
  api_key: string
  has_api_key?: boolean
  dataset_id: string
  dataset_name: string
  top_k: number
  score_threshold: number
  timeout_s: number
  updated_at?: string | null
}

export interface KnowledgeBaseProviderMeta {
  provider: KnowledgeBaseProvider
  label: string
  description: string
  base_url_hint: string
  api_key_hint: string
  dataset_label: string
}

export interface KnowledgeBaseDataset {
  id: string
  name: string
  document_count: number
  chunk_count: number
  description: string
}

export interface KnowledgeBaseDatasetList {
  datasets: KnowledgeBaseDataset[]
  total: number
  /** provider=auto 时返回实际识别到的服务商 */
  provider?: KnowledgeBaseProvider | ''
  provider_label?: string
}

export interface KnowledgeBaseHit {
  content: string
  score: number | null
  source: string
  dataset: string
}

export interface KnowledgeBaseTestResult {
  ok: boolean
  provider: KnowledgeBaseProvider
  provider_label: string
  latency_ms: number
  datasets: KnowledgeBaseDataset[]
  dataset_count: number
  dataset_id: string
  dataset_name: string
  sample_question: string
  hits: KnowledgeBaseHit[]
  warning: string
}

/** 第三方知识库连接（多连接，每条对应一个外部知识库） */
export interface ThirdPartyKnowledgeBase {
  id: string
  name: string
  enabled: boolean
  provider: KnowledgeBaseProvider
  provider_label: string
  base_url: string
  /** 读取时为掩码；保存时留空或回传掩码表示不修改 */
  api_key: string
  has_api_key: boolean
  dataset_id: string
  dataset_name: string
  top_k: number
  score_threshold: number
  timeout_s: number
  created_at?: string | null
  updated_at?: string | null
}

/** 新增/编辑第三方知识库的提交体 */
export interface ThirdPartyKnowledgeBasePayload {
  name?: string
  enabled?: boolean
  provider: KnowledgeBaseProvider
  base_url: string
  api_key: string
  dataset_id: string
  dataset_name?: string
  top_k?: number
  score_threshold?: number
  timeout_s?: number
}

// ---------------------------------------------------------------- 平台自有知识库
export type OwnKbType = 'document' | 'qa'

export interface OwnKnowledgeBase {
  id: string
  name: string
  description: string
  enabled: boolean
  kb_type: OwnKbType
  kb_type_label: string
  embedding_model_id: string
  embedding_model: string
  has_vector: boolean
  /** 分块大小（字） */
  chunk_size: number
  /** 分块重叠（字） */
  chunk_overlap: number
  /** auto 自动分块 | fixed 固定长度 */
  chunk_strategy: string
  /** 分块分隔符（按优先级递归切分） */
  separators: string[]
  /** auto 自动 | builtin 内置 | deep 深度解析（历史字段） */
  parser_engine: string
  /** 按文件类型的解析引擎规则；未配置的类型使用内置解析 */
  parser_engine_rules: OwnKnowledgeParserRule[]
  /** 是否开启多模态图像处理 */
  enable_multimodal: boolean
  /** 指定的 VLM 视觉模型 */
  vlm_model_id: string
  vlm_model: string
  created_by: string
  document_count: number
  chunk_count: number
  qa_count: number
  created_at?: string | null
  updated_at?: string | null
}

export interface OwnKnowledgeBasePayload {
  name: string
  description?: string
  enabled?: boolean
  kb_type?: OwnKbType
  embedding_model_id?: string
  chunk_size?: number
  chunk_overlap?: number
  chunk_strategy?: string
  separators?: string[]
  parser_engine?: string
  parser_engine_rules?: OwnKnowledgeParserRule[]
  enable_multimodal?: boolean
  vlm_model_id?: string
}

export interface OwnKnowledgeDocument {
  id: string
  kb_id: string
  title: string
  filename: string
  content_type: string
  size_bytes: number
  char_count: number
  chunk_count: number
  status: string
  error: string
  /** indexed | skipped | failed */
  vector_status: string
  vector_error: string
  /** 入库时实际使用的分块与解析设置 */
  chunk_size: number
  chunk_overlap: number
  chunk_strategy: string
  separators: string[]
  parser_engine: string
  /** 本文件被视觉模型描述并入库的图片数 */
  image_count: number
  /** 原文是否可用于重建知识（网页文档恒可重新抓取） */
  has_file: boolean
  created_by: string
  created_at?: string | null
}

export interface OwnKnowledgeQaPair {
  id: string
  kb_id: string
  question: string
  answer: string
  created_by: string
  created_at?: string | null
  updated_at?: string | null
}

export interface OwnKnowledgeQaPayload {
  question: string
  answer: string
}

/** 网页导入：抓取正文后按分块设置切片入库（留空沿用知识库默认值） */
export interface OwnKnowledgeWebpagePayload {
  url: string
  title?: string
  chunkSize?: number
  chunkOverlap?: number
  chunkStrategy?: string
  separators?: string[]
}

export interface OwnKnowledgeChunk {
  id: string
  doc_id: string
  ordinal: number
  content: string
}

export interface OwnKnowledgeHit {
  chunk_id: string
  kb_id: string
  doc_id: string
  doc_title: string
  filename: string
  ordinal: number
  content: string
  question: string
  kb_type: string
  score: number
  raw_score: number
  /** vector | keyword */
  retrieval: string
  matched_terms: string[]
}

export interface OwnKnowledgeSearchResult {
  question: string
  hits: OwnKnowledgeHit[]
  scanned: number
  elapsed_ms: number
  /** vector | keyword | hybrid */
  mode: string
  knowledge_bases: Array<{ id: string; name: string }>
}

export interface OwnKnowledgeKbTypeMeta {
  value: OwnKbType
  label: string
  description: string
}

/** 解析引擎 / 分块策略等枚举项 */
export interface OwnKnowledgeOption {
  value: string
  label: string
  description: string
  /** 解析引擎支持的扩展名（不含点） */
  file_types?: string[]
}

/** 按文件类型选择解析引擎的规则 */
export interface OwnKnowledgeParserRule {
  /** 扩展名（不含点），如 pdf、docx */
  file_types: string[]
  engine: string
}

export interface OwnKnowledgeEmbeddingModel {
  id: string
  name: string
  provider: string
  model: string
  is_default: boolean
}

export interface OwnKnowledgeVectorStatus {
  enabled: boolean
  ok: boolean
  url: string
  grpc: string
  message: string
}

export interface OwnKnowledgeMeta {
  extensions: string[]
  image_extensions: string[]
  max_size_mb: number
  max_images: number
  chunk_size: number
  chunk_overlap: number
  chunk_strategy: string
  separators: string[]
  parser_engine: string
  parser_engine_default: string
  kb_types: OwnKnowledgeKbTypeMeta[]
  chunk_strategies: OwnKnowledgeOption[]
  parser_engines: OwnKnowledgeOption[]
  embedding_models: OwnKnowledgeEmbeddingModel[]
  vision_models: OwnKnowledgeVisionModel[]
  vector: OwnKnowledgeVectorStatus
}

/** 可用于多模态图像描述的视觉模型 */
export interface OwnKnowledgeVisionModel {
  id: string
  name: string
  provider: string
  model: string
  is_default: boolean
}

// ---------------------------------------------------------------- 短信平台
export type SmsProvider = 'debug' | 'webhook' | 'huawei' | 'aliyun'

export interface SmsProviderMeta {
  provider: SmsProvider
  label: string
  description: string
}

export interface SmsConfig {
  enabled: boolean
  provider: SmsProvider
  code_ttl_sec: number
  resend_sec: number
  template_param: string
  webhook_url: string
  webhook_token: string
  huawei_app_key: string
  huawei_app_secret: string
  huawei_app_url: string
  huawei_sender: string
  huawei_signature: string
  huawei_template_id: string
  aliyun_access_key_id: string
  aliyun_access_key_secret: string
  aliyun_region: string
  aliyun_sign_name: string
  aliyun_template_code: string
  updated_at?: string | null
}

export interface SmsTestResult {
  ok: boolean
  provider: SmsProvider
  provider_label: string
  delivered: boolean
  debug_code: string
  message: string
}

// ---------------------------------------------------------------- 多 Agent 协作
export interface AgentTeamRole {
  name: string
  role: string
  description: string
  /** 成员模型模式：inherit 继承团队模型 / explicit 独立指定 / route 智能路由 */
  model_mode?: 'inherit' | 'explicit' | 'route'
  /** explicit 模式下选择的模型配置 id */
  model_config_id?: string | null
  /** 复用已有 Agent Preset：成员执行时应用该预设的提示词 / 技能 / MCP / 插件 */
  preset_id?: string | null
}

export interface AgentTeamConfig {
  /** 内置插件 dsh-agent-teams 是否启用；未启用时设置页只读 */
  plugin_enabled?: boolean
  enabled: boolean
  trigger: 'command' | 'always'
  max_members: number
  max_parallel: number
  max_tasks: number
  planning_mode: 'auto' | 'model' | 'template' | 'fast'
  task_timeout_s: number
  /** 质量门禁：需求→实现→验证→审查→集成，验证/审查不通过时团队结论为 fail */
  quality_gate?: boolean
  member_model_config_id: string | null
  /** 任务级智能路由策略：quality / speed / cost */
  routing_strategy?: 'quality' | 'speed' | 'cost'
  /** 模型故障切换：开启后主模型可恢复错误会按顺序切换备用模型 */
  failover_enabled?: boolean
  failover_model_ids?: string[]
  failover_retries?: number
  failover_timeout_s?: number
  roles: AgentTeamRole[]
  updated_at?: string | null
}

export type AgentTeamMemberStatus = 'idle' | 'working' | 'completed' | 'error'
export type AgentTeamTaskStatus =
  | 'pending'
  | 'in_progress'
  | 'completed'
  | 'failed'
  | 'skipped'
export type AgentTeamPhase =
  | 'planning'
  | 'executing'
  | 'synthesizing'
  | 'completed'
  | 'failed'

export interface AgentTeamFailoverEntry {
  attempt: number
  model: string
  provider: string
  config_id?: string | null
  label?: string
  role?: string
  outcome: 'failed' | 'success'
  kind?: string
  reason?: string
  elapsed_ms?: number
  /** 团队快照聚合后附带：发生切换的成员 */
  member?: string
}

export interface AgentTeamMember {
  name: string
  role: string
  description: string
  status: AgentTeamMemberStatus
  task_id: string | null
  output: string
  model: string
  /** 成员模型模式与选择原因（0.1.1） */
  model_mode?: 'inherit' | 'explicit' | 'route'
  model_config_id?: string | null
  model_reason?: string
  failover?: AgentTeamFailoverEntry[]
  /** 仅前端：成员实时流式输出（截断展示用） */
  live?: string
}

export interface AgentTeamTask {
  id: string
  subject: string
  assignee: string
  dependencies: string[]
  status: AgentTeamTaskStatus
  result_preview: string
  error: string
  duration_ms: number | null
  /** 质量门禁阶段：需求分析 / 实现 / 验证 / 审查 / 集成 */
  stage?: string
}

export interface AgentTeamState {
  team_id: string
  run_id: string
  session_id: string
  team_name: string
  goal: string
  status: 'running' | 'completed' | 'failed'
  phase: AgentTeamPhase
  plan_source: 'model' | 'template' | 'fast'
  plan_warning: string
  members: AgentTeamMember[]
  tasks: AgentTeamTask[]
  started_at: number
  ended_at: number | null
  duration_ms: number | null
  /** 质量门禁结论：pass / fail / 空（未启用） */
  verdict?: 'pass' | 'fail' | ''
  /** 未通过的验证/审查任务 id */
  gate_failures?: string[]
  /** 队长汇总使用的模型（0.1.1） */
  captain_model?: string
  routing_strategy?: 'quality' | 'speed' | 'cost' | ''
  failover_enabled?: boolean
  failover_trace?: AgentTeamFailoverEntry[]
}

/** 成员会话回放条目：一段推理/正文、一次工具调用或一条错误 */
export interface AgentTeamMemberTranscriptItem {
  kind: 'content' | 'reasoning' | 'tool' | 'error' | string
  text?: string
  tool?: string
  phase?: string
  content?: string
  is_error?: boolean
}

/** 单个成员在一次团队运行中的完整会话回放 */
export interface AgentTeamMemberTranscript {
  team_id: string
  team_name: string
  goal: string
  member: string
  role: string
  status: AgentTeamMemberStatus | ''
  model: string
  task_id: string | null
  task_subject: string
  prompt: string
  output: string
  items: AgentTeamMemberTranscriptItem[]
  truncated: boolean
  started_at: number | null
}

/** 团队看板列表项：统计与元信息，明细走详情接口 */
export interface AgentTeamSummary {
  team_id: string
  session_id: string
  run_id: string
  session_title: string
  team_name: string
  goal: string
  status: 'running' | 'completed' | 'failed'
  phase: AgentTeamPhase | ''
  plan_source: 'model' | 'template' | 'fast' | ''
  member_count: number
  task_total: number
  task_completed: number
  task_failed: number
  task_active: number
  started_at: number
  ended_at: number | null
  duration_ms: number | null
  updated_at: string | null
}

export interface AgentTeamPlanPreview {
  team_name: string
  members: Array<{
    name: string
    role: string
    description: string
    model?: string
    model_name?: string
    model_mode?: 'inherit' | 'explicit' | 'route'
    model_reason?: string
  }>
  tasks: Array<{
    id: string
    subject: string
    assignee: string
    dependencies: string[]
  }>
  source: 'model' | 'template' | 'fast'
  warning: string
}

/** 会话绑定的工作区 */
export interface SessionWorkspace {
  workspace_dir: string | null
  root: string
  is_default: boolean
}
