import request from './request'

/** 对话问题推荐配置（全局开关，默认关闭） */
export interface SuggestConfig {
  enabled: boolean
  /** 内容来源：kb=根据知识库生成；model=根据模型生成 */
  source: 'kb' | 'model'
  batch_size: number
  updated_at?: string | null
}

/** 一条推荐问题：source 标记生成来源 */
export interface SuggestQuestion {
  question: string
  source: 'qa' | 'doc' | 'keyword'
}

export interface SuggestQuestions {
  enabled: boolean
  kb_name?: string | null
  items: SuggestQuestion[]
}

export function getSuggestConfig() {
  return request.get<SuggestConfig>('/suggest/config')
}

export function updateSuggestConfig(data: Partial<SuggestConfig>) {
  return request.put<SuggestConfig>('/suggest/config', data)
}

export function getSuggestQuestions(sessionId: string, refresh = false) {
  return request.get<SuggestQuestions>('/suggest/questions', {
    params: { session_id: sessionId, refresh }
  })
}
