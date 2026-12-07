import request from './request'
import type {
  McpServer,
  McpTool,
  PlatformMcpAuth,
  PlatformServerInfo,
  PlatformServerTestResult
} from '@/types'

// ---- 平台自身 MCP Server ----

export function getPlatformServerInfo() {
  return request.get<PlatformServerInfo>('/mcp/platform-server')
}

export function testPlatformServer() {
  return request.get<PlatformServerTestResult>('/mcp/platform-server/test')
}

export function getPlatformServerAuth() {
  return request.get<PlatformMcpAuth>('/mcp/platform-server/auth')
}

export function updatePlatformServerAuth(tokenEnabled: boolean) {
  return request.put<PlatformMcpAuth>('/mcp/platform-server/auth', {
    token_enabled: tokenEnabled
  })
}

// ---- MCP 服务器 ----

export function listMcpServers() {
  return request.get<McpServer[]>('/mcp/servers')
}

export function createMcpServer(data: Partial<McpServer>) {
  return request.post<McpServer>('/mcp/servers', data)
}

export function updateMcpServer(id: string, data: Partial<McpServer>) {
  return request.put<McpServer>(`/mcp/servers/${id}`, data)
}

export function deleteMcpServer(id: string) {
  return request.delete(`/mcp/servers/${id}`)
}

export function toggleMcpServer(id: string) {
  return request.post(`/mcp/servers/${id}/toggle`)
}

export function listMcpServerTools(id: string, silent = false) {
  // 单台服务器的工具列表；连接失败时 error 字段带原因，HTTP 仍为 200
  return request.get<{ tools: McpTool[]; error: string | null }>(
    `/mcp/servers/${id}/tools`,
    { silent }
  )
}
