import request from './request'

export type MemoryType = 'user' | 'episodic' | 'semantic' | 'procedural'
export type MemoryStatus = 'pending' | 'active' | 'archived' | 'rejected'
export type MemoryScope = 'user' | 'agent' | 'team'
export type MemoryCategory = 'preference' | 'fact' | 'instruction'

/** 兼容旧接口：/memory/config 现在读写个人偏好 */
export interface MemoryConfig {
  enabled: boolean
  auto_capture: boolean
  inject_limit: number
  updated_at?: string | null
}

export interface MemoryPreference {
  enabled: boolean
  auto_capture: boolean
  token_budget: number
  max_recall: number
  updated_at?: string | null
}

/** 平台级运行策略（仅管理员可修改） */
export interface MemoryPolicy {
  enabled: boolean
  auto_capture: boolean
  inject_limit: number
  auto_extract_mode: 'rules' | 'hybrid'
  auto_organize: boolean
  review_policy: 'never' | 'low_confidence' | 'all'
  review_threshold: number
  retrieval_mode: 'keyword' | 'embedding' | 'hybrid'
  token_budget: number
  max_recall: number
  score_threshold: number
  permission_scope: 'private' | 'agent' | 'team'
  lifecycle_days: number
  extraction_model_id: string
  embedding_model_id: string
  updated_at?: string | null
}

export interface MemoryItem {
  id: string
  content: string
  category: MemoryCategory
  source: 'manual' | 'auto' | 'import'
  session_id?: string | null
  hits: number
  created_at: string
  memory_type?: MemoryType
  status?: MemoryStatus
  scope?: MemoryScope
  agent_id?: string | null
  team_id?: string | null
  importance?: number
  confidence?: number
  explicit?: boolean
  conflict_with?: string | null
  merged_into?: string | null
  review_note?: string
  valid_until?: string | null
  last_used_at?: string | null
  updated_at?: string | null
  /** run/start SSE 注入条目附带的综合相关度（字符串数字） */
  score?: string
}

export interface MemoryCenterItem extends Required<Pick<MemoryItem, 'id' | 'content' | 'category' | 'source' | 'hits' | 'created_at'>> {
  user_id: string
  memory_type: MemoryType
  status: MemoryStatus
  scope: MemoryScope
  session_id?: string | null
  agent_id?: string | null
  team_id?: string | null
  importance: number
  confidence: number
  explicit: boolean
  conflict_with?: string | null
  merged_into?: string | null
  review_note: string
  source_ref: string
  embedding_model: string
  updated_at?: string | null
  valid_until?: string | null
  last_used_at?: string | null
  archived_at?: string | null
}

export interface MemoryOverview {
  total: number
  by_type: Record<string, number>
  by_status: Record<string, number>
  pending: number
  conflicts: number
  recent_7d: number
  hits_total: number
  injected_7d: number
  tokens_7d: number
  latest: MemoryCenterItem[]
}

export interface MemoryCenterList {
  items: MemoryCenterItem[]
  total: number
  page: number
  page_size: number
}

export interface MemoryVersion {
  id: string
  item_id: string
  version: number
  change_type: string
  changed_by: string
  created_at: string
  snapshot: Record<string, unknown>
}

export interface MemoryRetrievalItem {
  id: string
  content: string
  memory_type: MemoryType
  category: MemoryCategory
  score: number
  relevance: number
  importance: number
  confidence: number
  recency: number
  usage: number
  tokens: number
  injected: boolean
  skip_reason: string
}

export interface MemoryRetrievalDebug {
  query: string
  mode: string
  embedding_used: boolean
  embedding_error: string
  latency_ms: number
  token_budget: number
  token_used: number
  max_recall: number
  threshold: number
  items: MemoryRetrievalItem[]
  skipped: { id: string; content: string; score: number; reason: string }[]
  log_id?: string | null
}

export interface MemoryRetrievalLog {
  id: string
  user_id: string
  session_id?: string | null
  run_id?: string | null
  query: string
  latency_ms: number
  token_used: number
  injected_count: number
  recall: { id: string; content: string; type?: string; score?: number; tokens?: number }[]
  skipped: { id: string; content: string; score?: number; reason?: string }[]
  created_at: string
}

/* ------------------------------------------------------------------ 兼容接口 */
export function getMemoryConfig() {
  return request.get<MemoryConfig>('/memory/config')
}

export function updateMemoryConfig(data: Partial<MemoryConfig>) {
  return request.put<MemoryConfig>('/memory/config', data)
}

export function listMemoryItems() {
  return request.get<MemoryItem[]>('/memory/items')
}

export function createMemoryItem(
  content: string,
  category: MemoryCategory = 'fact',
  extra: Partial<
    Pick<MemoryItem, 'memory_type' | 'scope' | 'agent_id' | 'team_id' | 'importance' | 'confidence' | 'explicit'>
  > = {}
) {
  return request.post<MemoryItem>('/memory/items', { content, category, ...extra })
}

export function deleteMemoryItem(id: string) {
  return request.delete<{ ok: boolean }>(`/memory/items/${id}`)
}

export function clearMemoryItems() {
  return request.delete<{ deleted: number }>('/memory/items')
}

/* ------------------------------------------------------------------ 配置 */
export function getMemoryPreferences() {
  return request.get<MemoryPreference>('/memory/preferences')
}

export function updateMemoryPreferences(data: Partial<MemoryPreference>) {
  return request.put<MemoryPreference>('/memory/preferences', data)
}

export function getMemoryPolicy() {
  return request.get<MemoryPolicy>('/memory/policy')
}

export function updateMemoryPolicy(data: Partial<MemoryPolicy>) {
  return request.put<MemoryPolicy>('/memory/policy', data)
}

/* ------------------------------------------------------------------ Center */
export function getMemoryOverview(userId?: string) {
  return request.get<MemoryOverview>('/memory/center/overview', { params: userId ? { user_id: userId } : {} })
}

export interface CenterItemQuery {
  memory_type?: MemoryType
  status?: MemoryStatus
  scope?: MemoryScope
  q?: string
  date_from?: string
  date_to?: string
  user_id?: string
  page?: number
  page_size?: number
}

export function listCenterItems(params: CenterItemQuery = {}) {
  return request.get<MemoryCenterList>('/memory/center/items', { params })
}

export function updateCenterItem(id: string, data: Partial<MemoryCenterItem>) {
  return request.put<MemoryCenterItem>(`/memory/center/items/${id}`, data)
}

export function reviewCenterItem(id: string, action: 'approve' | 'reject' | 'archive' | 'restore', note = '') {
  return request.post<MemoryCenterItem>(`/memory/center/items/${id}/review`, { action, note })
}

export function mergeCenterItems(
  sourceIds: string[],
  options: { content?: string; category?: MemoryCategory; memory_type?: MemoryType } = {}
) {
  return request.post<MemoryCenterItem>('/memory/center/items/merge', {
    source_ids: sourceIds,
    ...options
  })
}

export function listMemoryVersions(id: string) {
  return request.get<MemoryVersion[]>(`/memory/center/items/${id}/versions`)
}

export function debugMemoryRetrieval(params: {
  q: string
  agent_id?: string
  team_id?: string
  mode?: string
  max_recall?: number
  token_budget?: number
  threshold?: number
}) {
  return request.get<MemoryRetrievalDebug>('/memory/center/retrieval/debug', { params })
}

export function listRetrievalLogs(limit = 20) {
  return request.get<MemoryRetrievalLog[]>('/memory/center/retrieval/logs', { params: { limit } })
}

export function archiveExpiredMemories() {
  return request.post<{ archived: number }>('/memory/center/maintenance/archive')
}
