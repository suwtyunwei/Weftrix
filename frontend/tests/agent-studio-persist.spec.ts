import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { AgentConfig } from '@/api/agents'
import {
  resumePendingGeneration,
  useAgentStudio
} from '@/composables/agentStudio'

const agentsApi = vi.hoisted(() => ({
  generateAgent: vi.fn(),
  generateAgentFromFiles: vi.fn(),
  createAgent: vi.fn(),
  getAgentCatalog: vi.fn(),
  cancelAgentGeneration: vi.fn()
}))

vi.mock('@/api/agents', () => agentsApi)

const CONFIG: AgentConfig = {
  name: '运维助手',
  description: '测试配置',
  system_prompt: '你是运维助手',
  mode: 'aiops',
  mcp_server_ids: [],
  plugin_ids: [],
  skill_ids: [],
  kb_dataset_id: null,
  kb_dataset_name: '',
  suggest_enabled: false,
  citation_enabled: false,
  workflow: ['采集指标'],
  tool_plan: []
}

describe('AgentStudio · 生成状态跨页面保留', () => {
  beforeEach(() => {
    vi.useRealTimers()
    vi.clearAllMocks()
    sessionStorage.clear()
    const studio = useAgentStudio()
    studio.resetAll()
    studio.prompt.value = ''
  })

  it('生成中离开页面再回来，状态与进度仍在，完成后仍是预览', async () => {
    vi.useFakeTimers()
    agentsApi.getAgentCatalog.mockResolvedValue({
      data: { mcp: [], plugins: [], skills: [], datasets: [], appearance: {} }
    })

    let resolveGenerate: (value: unknown) => void = () => {}
    agentsApi.generateAgent.mockReturnValue(
      new Promise((resolve) => {
        resolveGenerate = resolve
      })
    )

    const studio = useAgentStudio()
    studio.prompt.value = '创建一个 AIOps 运维助手，查询 Prometheus 指标'
    const pending = studio.generate()
    expect(studio.stage.value).toBe('generating')

    // 模拟路由切换到其他页面后重新进入：取到的应是同一份模块级状态
    const afterRemount = useAgentStudio()
    expect(afterRemount.stage.value).toBe('generating')
    expect(afterRemount.prompt.value).toContain('AIOps')

    resolveGenerate({ data: { config: { ...CONFIG }, warnings: ['已自动忽略停用能力'] } })
    await Promise.resolve()
    await vi.advanceTimersByTimeAsync(600)
    await pending

    expect(afterRemount.stage.value).toBe('preview')
    expect(afterRemount.preview.value?.name).toBe('运维助手')
    expect(afterRemount.warnings.value).toHaveLength(1)
    vi.useRealTimers()
  })

  it('刷新页面后从会话快照恢复生成进度并完成生成', async () => {
    vi.useFakeTimers()
    agentsApi.getAgentCatalog.mockResolvedValue({
      data: { mcp: [], plugins: [], skills: [], datasets: [], appearance: {} }
    })
    agentsApi.generateAgent.mockResolvedValue({
      data: { config: { ...CONFIG }, warnings: [] }
    })

    const studio = useAgentStudio()
    studio.resetAll()
    sessionStorage.setItem(
      'agent-studio.pending-generation',
      JSON.stringify({
        prompt: '恢复测试：创建一个 AIOps 运维助手',
        modelId: '',
        startedAt: Date.now() - 5200
      })
    )

    const pending = resumePendingGeneration()
    expect(studio.stage.value).toBe('generating')
    expect(studio.elapsedSec.value).toBeGreaterThanOrEqual(5)
    expect(studio.resumedGeneration.value).toBe(true)

    await vi.advanceTimersByTimeAsync(600)
    await pending

    expect(studio.stage.value).toBe('preview')
    expect(studio.preview.value?.name).toBe('运维助手')
    expect(studio.prompt.value).toContain('恢复测试')
    expect(sessionStorage.getItem('agent-studio.pending-generation')).toBeNull()
    vi.useRealTimers()
  })

  it('超过 5 分钟的过期任务不再恢复，也不会重新请求', async () => {
    agentsApi.generateAgent.mockResolvedValue({
      data: { config: { ...CONFIG }, warnings: [] }
    })
    const studio = useAgentStudio()
    studio.resetAll()
    sessionStorage.setItem(
      'agent-studio.pending-generation',
      JSON.stringify({
        prompt: '过期任务',
        modelId: '',
        startedAt: Date.now() - 6 * 60 * 1000
      })
    )

    await resumePendingGeneration()

    expect(studio.stage.value).toBe('idle')
    expect(agentsApi.generateAgent).not.toHaveBeenCalled()
    expect(sessionStorage.getItem('agent-studio.pending-generation')).toBeNull()
  })

  it('添加附件后走文件上传生成，并在切换页面后保留', async () => {
    vi.useFakeTimers()
    agentsApi.getAgentCatalog.mockResolvedValue({
      data: { mcp: [], plugins: [], skills: [], datasets: [], appearance: {} }
    })
    agentsApi.generateAgentFromFiles.mockResolvedValue({
      data: {
        config: { ...CONFIG, name: '附件智能体' },
        warnings: ['已解析附件：需求.md']
      }
    })

    const studio = useAgentStudio()
    const file = new File(['# 需求\n构建一个运维助手'], '需求.md', {
      type: 'text/markdown'
    })
    studio.addFiles([file])
    expect(studio.attachments.value).toHaveLength(1)
    expect(studio.attachments.value[0].isImage).toBe(false)

    const pending = studio.generate()
    expect(agentsApi.generateAgentFromFiles).toHaveBeenCalledWith('', [file])
    await vi.advanceTimersByTimeAsync(600)
    await pending

    const afterRemount = useAgentStudio()
    expect(afterRemount.stage.value).toBe('preview')
    expect(afterRemount.preview.value?.name).toBe('附件智能体')
    expect(afterRemount.warnings.value[0]).toContain('已解析附件')
    vi.useRealTimers()
  })

  it('创建成功后切换页面回来，仍显示成功结果', async () => {
    agentsApi.createAgent.mockResolvedValue({
      data: {
        preset_id: 'preset_1',
        deployment: {
          agent_id: 'agent_1',
          preset_id: 'preset_1',
          name: '运维助手',
          description: '',
          enabled: true,
          api_key: 'wxk_x',
          widget_token: 'wwd_x',
          appearance: {},
          allowed_origins: [],
          call_count: 0,
          message_count: 0,
          last_used_at: null,
          created_at: null,
          preset_name: '运维助手',
          preset_mode: 'aiops',
          preset_kb_name: null
        }
      }
    })

    const studio = useAgentStudio()
    studio.preview.value = { ...CONFIG }
    await studio.confirmCreate()

    expect(studio.stage.value).toBe('created')
    const afterRemount = useAgentStudio()
    expect(afterRemount.created.value?.deployment.agent_id).toBe('agent_1')
    expect(afterRemount.stage.value).toBe('created')
  })
})
