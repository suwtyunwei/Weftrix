import request from './request'

export interface AgentAppearance {
  assistant_name: string
  subtitle: string
  welcome: string
  theme_color: string
  avatar: string
  icon: string
  position: 'bottom-right' | 'bottom-left'
  width: number
  height: number
}

export interface AgentConfig {
  name: string
  description: string
  system_prompt: string
  mode: 'standard' | 'aiops' | 'creator' | 'plugin' | 'coding'
  mcp_server_ids: string[]
  plugin_ids: string[]
  skill_ids: string[]
  kb_dataset_id: string | null
  kb_dataset_name: string
  suggest_enabled: boolean
  citation_enabled: boolean
  /** 绑定的运行模型；为空表示跟随平台默认模型 */
  model_config_id?: string | null
  workflow: string[]
  tool_plan: { name: string; type: string; usage: string }[]
  summary?: string
  generated_by?: 'model' | 'rules'
}

export interface AgentCatalogItem {
  id: string
  name: string
  description?: string
  enabled: boolean
  transport?: string
  kind?: string
}

export interface AgentCatalog {
  mcp: AgentCatalogItem[]
  plugins: AgentCatalogItem[]
  skills: AgentCatalogItem[]
  datasets: AgentCatalogItem[]
  appearance: AgentAppearance
}

export interface AgentDeployment {
  agent_id: string
  preset_id: string
  name: string
  description: string
  enabled: boolean
  api_key: string
  widget_token: string
  appearance: AgentAppearance
  allowed_origins: string[]
  /** 每个 IP 每分钟最大请求数；0 表示不限制 */
  rate_limit_per_minute: number
  /** 对外智能体的运行权限：只读 / 工作区写入 / 完全访问 */
  access_mode: 'readonly' | 'workspace' | 'full'
  /** 是否允许联网搜索 / 终端出网 */
  web_search: boolean
  current_version_id: string | null
  canary_version_id: string | null
  canary_percent: number
  call_count: number
  message_count: number
  last_used_at: string | null
  created_at: string | null
  /** 创建者账号 */
  created_by: string | null
  preset_name: string
  preset_mode: string
  preset_kb_name: string | null
}

export interface AgentCreated {
  preset_id: string
  deployment: AgentDeployment
}

export interface AgentStatsItem {
  date: string
  total: number
  success: number
  failed: number
  tokens: number
  avg_latency_ms: number
}

export interface AgentStats {
  call_count: number
  message_count: number
  last_used_at: string | null
  today_calls: number
  success_rate: number
  total_tokens: number
  avg_latency_ms: number
  satisfaction_rate: number
  feedback_up: number
  feedback_down: number
  top_questions: string[]
  series: AgentStatsItem[]
}

export interface AgentCallItem {
  id: string
  session_id: string
  channel: string
  status: string
  latency_ms: number
  tokens: number
  question: string
  created_at: string
}

export interface AgentVersion {
  id: string
  agent_id: string
  label: string
  created_by: string
  created_at: string | null
}

/** AI 指令解析结果：patch 为可直接合并进配置的补丁 */
export interface AgentInstructionResult {
  reply: string
  patch: Partial<AgentConfig>
  notes: string[]
  generated_by: 'mock' | 'model'
}

export interface AgentConflictItem {
  id: string
  severity: 'error' | 'warning'
  target: string
  target_label: string
  title: string
  detail: string
  suggestion: string
  fix: Partial<AgentConfig>
}

export interface AgentConflictResult {
  conflicts: AgentConflictItem[]
  checked_at: string
  generated_by: 'mock' | 'model'
}

export interface AgentSandboxResult {
  reply: string
  latency_ms: number
  tokens: number
  model: string
}

export function getAgentCatalog() {
  return request.get<AgentCatalog>('/agents/catalog')
}

/** 对话式配置：自然语言指令 → 配置补丁（后端 AI 接口，当前 Mock 推演） */
export function refineAgentConfig(instruction: string, config: AgentConfig) {
  return request.post<AgentInstructionResult>('/agents/assistant/instruction', {
    instruction,
    config
  })
}

/** 智能冲突检测：完整配置 → 冲突清单与修复补丁 */
export function detectAgentConflicts(config: AgentConfig) {
  return request.post<AgentConflictResult>('/agents/assistant/conflicts', { config })
}

/** 伴生沙箱：基于最新配置触发一次静默测试 */
export function runAgentSandbox(config: AgentConfig, question = '') {
  return request.post<AgentSandboxResult>('/agents/assistant/sandbox', {
    config,
    question
  })
}

export interface AgentMcpInput {
  name?: string
  url: string
  token?: string
}

/** 能力智能预判的预选结果：生成时强制绑定到智能体 */
export interface AgentCapabilityPreset {
  plugin_ids?: string[]
  skill_ids?: string[]
  kb_dataset_id?: string | null
}

/** 当前一键生成请求的取消控制器：取消后立即中断后端生成请求 */
let generationAbort: AbortController | null = null

function withGenerationSignal<T>(
  run: (signal: AbortSignal) => Promise<T>
): Promise<T> {
  generationAbort?.abort()
  const controller = new AbortController()
  generationAbort = controller
  return run(controller.signal).finally(() => {
    if (generationAbort === controller) generationAbort = null
  })
}

/** 取消正在进行的一键生成（无进行中的请求时为空操作） */
export function cancelAgentGeneration() {
  generationAbort?.abort()
  generationAbort = null
}

export function generateAgent(
  prompt: string,
  modelConfigId?: string,
  preset?: AgentCapabilityPreset
) {
  return withGenerationSignal((signal) =>
    request.post<{ config: AgentConfig; warnings: string[] }>(
      '/agents/generate',
      {
        prompt,
        model_config_id: modelConfigId || null,
        plugin_ids: preset?.plugin_ids ?? [],
        skill_ids: preset?.skill_ids ?? [],
        kb_dataset_id: preset?.kb_dataset_id ?? null
      },
      { timeout: 300000, signal }
    )
  )
}

/** 上传文档/图片生成配置：后端抽取附件文本后走同一套生成流程 */
export function generateAgentFromFiles(
  prompt: string,
  files: File[],
  modelConfigId?: string,
  preset?: AgentCapabilityPreset
) {
  const form = new FormData()
  form.append('prompt', prompt)
  form.append('model_config_id', modelConfigId || '')
  ;(preset?.plugin_ids ?? []).forEach((id) => form.append('plugin_ids', id))
  ;(preset?.skill_ids ?? []).forEach((id) => form.append('skill_ids', id))
  if (preset?.kb_dataset_id) form.append('kb_dataset_id', preset.kb_dataset_id)
  files.forEach((file) => form.append('files', file))
  return withGenerationSignal((signal) =>
    request.post<{ config: AgentConfig; warnings: string[] }>(
      '/agents/generate-from-files',
      form,
      { timeout: 300000, signal }
    )
  )
}

export function createAgent(config: Partial<AgentConfig>) {
  return request.post<AgentCreated>('/agents', { config })
}

export function listAgents() {
  return request.get<AgentDeployment[]>('/agents')
}

export function getAgent(agentId: string) {
  return request.get<AgentDeployment>(`/agents/${agentId}`)
}

export function updateAgent(agentId: string, data: Record<string, unknown>) {
  return request.put<AgentDeployment>(`/agents/${agentId}`, data)
}

export function rotateAgentKey(agentId: string, kind: 'api' | 'widget') {
  return request.post<{ kind: 'api' | 'widget'; value: string }>(
    `/agents/${agentId}/rotate-key`,
    null,
    { params: { kind } }
  )
}

export function deleteAgent(agentId: string) {
  return request.delete(`/agents/${agentId}`)
}

export function getAgentStats(agentId: string) {
  return request.get<AgentStats>(`/agents/${agentId}/stats`)
}

/** 一键克隆：复制预设与发布配置，返回新的对外智能体 */
export function cloneAgent(agentId: string) {
  return request.post<AgentDeployment>(`/agents/${agentId}/clone`)
}

/** 按天获取调用明细（问题 / 通道 / Token / 耗时） */
export function listAgentCalls(agentId: string, date: string) {
  return request.get<AgentCallItem[]>(`/agents/${agentId}/calls`, {
    params: { date }
  })
}

export function listAgentVersions(agentId: string) {
  return request.get<AgentVersion[]>(`/agents/${agentId}/versions`)
}

export function createAgentVersion(agentId: string) {
  return request.post<AgentVersion>(`/agents/${agentId}/versions`)
}

export function rollbackAgentVersion(agentId: string, versionId: string) {
  return request.post<AgentDeployment>(
    `/agents/${agentId}/versions/${versionId}/rollback`
  )
}

export function setAgentCanary(
  agentId: string,
  versionId: string | null,
  percent: number
) {
  return request.put<AgentDeployment>(`/agents/${agentId}/canary`, {
    version_id: versionId,
    percent
  })
}
