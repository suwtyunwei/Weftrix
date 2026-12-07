import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'

import type { AgentConfig } from '@/api/agents'
import { useAgentCopilot } from '@/composables/agentCopilot'

const copilotApi = vi.hoisted(() => ({
  refineAgentConfig: vi.fn(),
  detectAgentConflicts: vi.fn(),
  runAgentSandbox: vi.fn()
}))

vi.mock('@/api/agents', () => copilotApi)

function makeConfig(): AgentConfig {
  return {
    name: '运维助手',
    description: '负责日常运维问答',
    system_prompt: '你是一名运维助手',
    mode: 'aiops',
    mcp_server_ids: [],
    plugin_ids: [],
    skill_ids: [],
    kb_dataset_id: null,
    kb_dataset_name: '',
    suggest_enabled: false,
    citation_enabled: false,
    workflow: ['接收问题'],
    tool_plan: []
  }
}

function emptyConflicts() {
  return { data: { conflicts: [], checked_at: '', generated_by: 'mock' } }
}

describe('AgentCopilot · 对话式配置与伴生沙箱', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    copilotApi.refineAgentConfig.mockReset()
    copilotApi.detectAgentConflicts.mockReset()
    copilotApi.runAgentSandbox.mockReset()
    copilotApi.detectAgentConflicts.mockResolvedValue(emptyConflicts())
    copilotApi.runAgentSandbox.mockResolvedValue({
      data: { reply: '已就绪', latency_ms: 320, tokens: 3, model: 'copilot-mock' }
    })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('自然语言指令解析后合并补丁并流式回显', async () => {
    copilotApi.refineAgentConfig.mockResolvedValue({
      data: {
        reply: '已补充专业表达规范',
        patch: { system_prompt: '更专业的提示词', workflow: ['识别意图', '组织答复'] },
        notes: ['已补充专业表达规范'],
        generated_by: 'mock'
      }
    })
    const config = ref<AgentConfig>(makeConfig())
    const copilot = useAgentCopilot(config, ref(true))
    await vi.advanceTimersByTimeAsync(0)

    copilot.instruction.value = '优化提示词让它更专业'
    const pending = copilot.submitInstruction()
    await vi.advanceTimersByTimeAsync(600)
    await pending

    expect(copilotApi.refineAgentConfig).toHaveBeenCalledWith(
      '优化提示词让它更专业',
      expect.objectContaining({ name: '运维助手' })
    )
    expect(config.value.system_prompt).toBe('更专业的提示词')
    expect(config.value.workflow).toEqual(['识别意图', '组织答复'])
    expect(copilot.reply.value).toBe('已补充专业表达规范')
    expect(copilot.instructionNotes.value).toEqual(['已补充专业表达规范'])
    expect(copilot.submitting.value).toBe(false)
    expect(copilot.instruction.value).toBe('')
  })

  it('冲突卡片支持一键修复，并在修复后重新校验', async () => {
    const conflict = {
      id: 'kb-required',
      severity: 'error' as const,
      target: 'kb',
      target_label: '知识库',
      title: '提示词要求检索知识库，但未绑定知识库',
      detail: '运行时无法获得资料',
      suggestion: '绑定知识库',
      fix: {
        kb_dataset_id: 'own:kb1',
        kb_dataset_name: '运维知识库',
        citation_enabled: true
      }
    }
    const config = ref<AgentConfig>(makeConfig())
    const copilot = useAgentCopilot(config, ref(true))
    await vi.advanceTimersByTimeAsync(0)

    copilotApi.detectAgentConflicts.mockResolvedValueOnce({
      data: { conflicts: [conflict], checked_at: '', generated_by: 'mock' }
    })
    await copilot.checkConflicts()
    expect(copilot.conflicts.value).toHaveLength(1)
    expect(copilot.conflictTargets.value.has('kb')).toBe(true)

    const pending = copilot.fixConflict(copilot.conflicts.value[0])
    await vi.advanceTimersByTimeAsync(1200)
    await pending
    await nextTick()

    expect(config.value.kb_dataset_id).toBe('own:kb1')
    expect(config.value.citation_enabled).toBe(true)
    expect(copilot.conflicts.value).toHaveLength(0)
    expect(copilotApi.detectAgentConflicts).toHaveBeenCalledTimes(2)
  })

  it('配置变更 1.5 秒防抖后自动触发沙箱并流式渲染', async () => {
    copilotApi.runAgentSandbox
      .mockResolvedValueOnce({
        data: { reply: '初始回复', latency_ms: 320, tokens: 4, model: 'copilot-mock' }
      })
      .mockResolvedValueOnce({
        data: { reply: '最新配置已生效', latency_ms: 280, tokens: 6, model: 'copilot-mock' }
      })

    const config = ref<AgentConfig>(makeConfig())
    const copilot = useAgentCopilot(config, ref(true))
    await vi.advanceTimersByTimeAsync(400)

    expect(copilotApi.runAgentSandbox).toHaveBeenCalledTimes(1)
    expect(copilot.sandboxMessages.value).toHaveLength(1)
    expect(copilot.sandboxMessages.value[0].content).toBe('初始回复')

    config.value = { ...config.value, description: '更新后的描述' }
    await nextTick()
    await vi.advanceTimersByTimeAsync(1200)
    expect(copilotApi.runAgentSandbox).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(500)
    await nextTick()
    await vi.advanceTimersByTimeAsync(100)

    expect(copilotApi.runAgentSandbox).toHaveBeenCalledTimes(2)
    expect(copilot.sandboxMessages.value).toHaveLength(1)
    expect(copilot.sandboxMessages.value[0].content).toBe('最新配置已生效')
    expect(copilot.sandboxMessages.value[0].streaming).toBe(false)
  })

  it('指令为空时不发起 AI 请求', async () => {
    const config = ref<AgentConfig>(makeConfig())
    const copilot = useAgentCopilot(config, ref(true))
    await vi.advanceTimersByTimeAsync(0)

    copilot.instruction.value = '   '
    await copilot.submitInstruction()

    expect(copilotApi.refineAgentConfig).not.toHaveBeenCalled()
  })
})
