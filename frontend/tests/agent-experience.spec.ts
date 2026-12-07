import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import ElementPlus from 'element-plus'

import AgentExperienceView from '@/views/agents/AgentExperienceView.vue'

const agentsApi = vi.hoisted(() => ({
  getAgent: vi.fn()
}))

const chatApi = vi.hoisted(() => ({
  createSession: vi.fn(),
  createRun: vi.fn(),
  deleteSession: vi.fn(),
  listMessages: vi.fn(),
  runStreamUrl: vi.fn((sid: string, rid: string) => `/stream/${sid}/${rid}`)
}))

const tracesApi = vi.hoisted(() => ({
  getRunTrajectory: vi.fn()
}))

vi.mock('@/api/agents', () => agentsApi)
vi.mock('@/api/chat', () => chatApi)
vi.mock('@/api/traces', () => tracesApi)
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { agentId: 'agent_1' } }),
  useRouter: () => ({ push: vi.fn() })
}))

const AGENT = {
  agent_id: 'agent_1',
  preset_id: 'p1',
  name: '运维助手',
  description: '专注于指标、日志与链路的排障助手',
  enabled: true,
  api_key: 'wxk_test',
  widget_token: 'wwd_test',
  appearance: {
    assistant_name: '小维',
    subtitle: 'AI 运维助手',
    welcome: '把告警交给我，我来定位。',
    theme_color: '#3b82f6',
    avatar: '',
    icon: '🛠️',
    position: 'bottom-right',
    width: 384,
    height: 600
  },
  allowed_origins: [],
  rate_limit_per_minute: 0,
  current_version_id: null,
  canary_version_id: null,
  canary_percent: 0,
  call_count: 0,
  message_count: 0,
  last_used_at: null,
  created_at: null,
  created_by: 'admin',
  preset_name: '运维助手',
  preset_mode: 'aiops',
  preset_kb_name: null
}

const TRAJECTORY = {
  run_id: 'run_1',
  session_id: 's1',
  started_at: '2026-12-05T08:00:00+00:00',
  ended_at: '2026-12-05T08:00:03+00:00',
  duration_ms: 3200,
  round_count: 1,
  tool_call_count: 1,
  step_count: 2,
  status: 'ok',
  model: 'deepseek-chat',
  finish_reason: 'stop',
  input_preview: '你好',
  error_count: 0,
  image_count: 0,
  file_count: 0,
  rounds: [
    {
      index: 0,
      started_at: '2026-12-05T08:00:00+00:00',
      ended_at: '2026-12-05T08:00:03+00:00',
      duration_ms: 3000,
      model: 'deepseek-chat',
      tool_calls: 1,
      step_count: 2,
      steps: [
        {
          seq: 1,
          kind: 'tool',
          title: '调用 kb_search',
          status: 'completed',
          started_at: '2026-12-05T08:00:00+00:00',
          duration_ms: 320,
          content: '检索到 3 条知识库记录',
          content_truncated: false,
          meta: {}
        },
        {
          seq: 2,
          kind: 'assistant',
          title: '生成回答',
          status: 'completed',
          started_at: '2026-12-05T08:00:01+00:00',
          duration_ms: 2400,
          content: '',
          content_truncated: false,
          meta: {}
        }
      ]
    }
  ]
}

class MockEventSource {
  static instances: MockEventSource[] = []

  onmessage: ((event: MessageEvent) => void) | null = null
  onerror: (() => void) | null = null
  closed = false

  constructor(public url: string) {
    MockEventSource.instances.push(this)
  }

  close() {
    this.closed = true
  }
}

function bindDefaults() {
  agentsApi.getAgent.mockResolvedValue({ data: AGENT })
  chatApi.createSession.mockResolvedValue({
    data: { id: 's1', title: '体验 · 小维', preset_id: 'p1' }
  })
  chatApi.createRun.mockResolvedValue({
    data: { run_id: 'run_1', session_id: 's1' }
  })
  chatApi.deleteSession.mockResolvedValue({ data: { ok: true } })
  chatApi.listMessages.mockResolvedValue({ data: [] })
  tracesApi.getRunTrajectory.mockResolvedValue({ data: TRAJECTORY })
}

async function mountView() {
  const wrapper = mount(AgentExperienceView, {
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
  await flushPromises()
  return wrapper
}

function emitStream(event: Record<string, unknown>) {
  const source = MockEventSource.instances[MockEventSource.instances.length - 1]
  source.onmessage?.({ data: JSON.stringify(event) } as MessageEvent)
}

describe('智能体沉浸式体验页', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    MockEventSource.instances = []
    vi.stubGlobal('EventSource', MockEventSource)
    localStorage.setItem('aiops_token', 'test-token')
    localStorage.removeItem('agent-experience-thinking')
    sessionStorage.clear()
    bindDefaults()
  })

  it('空状态展示欢迎语，快捷胶囊可触发发送并流式渲染回答', async () => {
    const wrapper = await mountView()

    expect(wrapper.text()).toContain('我是您的「小维」，已就绪')
    expect(wrapper.findAll('.quick-chip')).toHaveLength(3)

    await wrapper.findAll('.quick-chip')[0].trigger('click')
    await flushPromises()

    expect(chatApi.createSession).toHaveBeenCalledWith(
      expect.objectContaining({ preset_id: 'p1' })
    )
    expect(chatApi.createRun).toHaveBeenCalledTimes(1)
    const payload = chatApi.createRun.mock.calls[0][1]
    expect(payload.text).toContain('支持上传哪些格式')
    expect(MockEventSource.instances).toHaveLength(1)

    emitStream({ event_type: 'message/delta', payload: { text: '已收到，' } })
    emitStream({ event_type: 'message/delta', payload: { text: '我来处理。' } })
    await nextTick()
    expect(wrapper.text()).toContain('已收到，我来处理。')

    emitStream({ event_type: 'run/end', payload: {} })
    await flushPromises()
    expect(wrapper.findAll('.ai-actions')).toHaveLength(1)
    expect(MockEventSource.instances[0].closed).toBe(true)
    wrapper.unmount()
  })

  it('拖拽文件生成文件卡片、可删除，并随消息提交附件', async () => {
    const wrapper = await mountView()
    const file = new File(['hello'], 'report.pdf', { type: 'application/pdf' })

    const dropEvent = new Event('drop', { bubbles: true }) as Event & {
      dataTransfer: { files: File[] }
    }
    dropEvent.dataTransfer = { files: [file] }
    wrapper.find('.xp-page').element.dispatchEvent(dropEvent)
    await nextTick()

    expect(wrapper.findAll('.file-card')).toHaveLength(1)
    expect(wrapper.text()).toContain('report.pdf')

    await wrapper.find('.file-del').trigger('click')
    expect(wrapper.findAll('.file-card')).toHaveLength(0)

    const dropEvent2 = new Event('drop', { bubbles: true }) as Event & {
      dataTransfer: { files: File[] }
    }
    dropEvent2.dataTransfer = { files: [file] }
    wrapper.find('.xp-page').element.dispatchEvent(dropEvent2)
    await nextTick()

    await wrapper.find('.send-btn').trigger('click')
    await flushPromises()
    expect(chatApi.createRun).toHaveBeenCalledTimes(1)
    const payload = chatApi.createRun.mock.calls[0][1]
    expect(payload.attachments).toHaveLength(1)
    expect(payload.attachments[0].name).toBe('report.pdf')
    wrapper.unmount()
  })

  it('开启思考过程：展示思考卡片、可展开收起并打开深度思考轨迹', async () => {
    const wrapper = await mountView()
    await wrapper.find('textarea').setValue('分析一下磁盘告警')
    await wrapper.find('.send-btn').trigger('click')
    await flushPromises()

    expect(wrapper.find('.think-card').exists()).toBe(true)
    expect(wrapper.text()).toContain('正在思考中')
    expect(wrapper.find('.cot-trace-btn').exists()).toBe(false)

    emitStream({
      event_type: 'message/reasoning/delta',
      payload: { text: '先定位告警来源，再检索知识库。' }
    })
    emitStream({ event_type: 'message/delta', payload: { text: '结论：磁盘使用率过高。' } })
    await flushPromises()

    expect(wrapper.text()).toContain('已深度思考 (耗时')
    expect(wrapper.text()).not.toContain('正在思考中')
    expect(wrapper.find('.think-body').isVisible()).toBe(false)

    await wrapper.find('.think-head').trigger('click')
    await flushPromises()
    expect(wrapper.find('.think-body').isVisible()).toBe(true)
    expect(wrapper.text()).toContain('先定位告警来源')

    await wrapper.find('.cot-trace-btn').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('深度思考轨迹')
    expect(document.body.textContent).toContain('意图识别')
    expect(document.body.textContent).toContain('知识库检索')
    expect(document.body.textContent).toContain('插件 / MCP 调用')
    wrapper.unmount()
  })

  it('关闭思考过程后不显示卡片和轨迹按钮，仅保留最终回答', async () => {
    localStorage.setItem('agent-experience-thinking', '0')
    const wrapper = await mountView()
    expect(wrapper.find('.think-toggle .el-switch').classes()).not.toContain('is-checked')

    await wrapper.find('textarea').setValue('你好')
    await wrapper.find('.send-btn').trigger('click')
    await flushPromises()
    expect(wrapper.find('.think-card').exists()).toBe(false)

    emitStream({
      event_type: 'message/reasoning/delta',
      payload: { text: '这段思考不应显示' }
    })
    emitStream({ event_type: 'message/delta', payload: { text: '最终回答' } })
    emitStream({ event_type: 'run/end', payload: {} })
    await flushPromises()

    expect(wrapper.find('.think-card').exists()).toBe(false)
    expect(wrapper.find('.cot-trace-btn').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('这段思考不应显示')
    expect(wrapper.text()).toContain('最终回答')
    wrapper.unmount()
  })

  it('思考开关状态写入 localStorage 并在刷新后恢复', async () => {
    const first = await mountView()
    const toggle = first.find('.think-toggle .el-switch')
    expect(toggle.classes()).toContain('is-checked')
    await toggle.trigger('click')
    await flushPromises()
    expect(localStorage.getItem('agent-experience-thinking')).toBe('0')
    first.unmount()

    const second = await mountView()
    expect(second.find('.think-toggle .el-switch').classes()).not.toContain('is-checked')
    second.unmount()
  })

  it('组件卸载时关闭流式连接，避免事件源泄漏', async () => {
    const wrapper = await mountView()
    await wrapper.find('textarea').setValue('测试泄漏')
    await wrapper.find('.send-btn').trigger('click')
    await flushPromises()
    expect(MockEventSource.instances).toHaveLength(1)

    wrapper.unmount()
    expect(MockEventSource.instances[0].closed).toBe(true)
  })

  it('推理中刷新页面：恢复对话、思考记录并重连流式继续渲染', async () => {
    const first = await mountView()
    await first.find('textarea').setValue('你好')
    await first.find('.send-btn').trigger('click')
    await flushPromises()

    emitStream({
      event_type: 'message/reasoning/delta',
      payload: { text: '先分析问题，再检索资料。' }
    })
    emitStream({ event_type: 'message/delta', payload: { text: '已收到' } })
    await nextTick()
    expect(first.text()).toContain('先分析问题，再检索资料。')

    first.unmount()

    const second = await mountView()
    expect(second.text()).toContain('你好')
    expect(second.find('.think-card').exists()).toBe(true)
    expect(second.text()).toContain('正在思考中')
    // 已复用原会话并重连原 run，不再新建会话
    expect(chatApi.createSession).toHaveBeenCalledTimes(1)
    expect(MockEventSource.instances).toHaveLength(2)
    expect(MockEventSource.instances[1].url).toContain('run_1')

    // 服务端 backlog 重放：先清空再重建，避免重复内容
    emitStream({
      event_type: 'message/reasoning/delta',
      payload: { text: '先分析问题，再检索资料。' }
    })
    emitStream({ event_type: 'message/delta', payload: { text: '已收到，' } })
    emitStream({ event_type: 'message/delta', payload: { text: '这就处理。' } })
    emitStream({ event_type: 'run/end', payload: {} })
    await flushPromises()

    const answer = second.find('.bubble.ai .md-body')
    expect(answer.text()).toBe('已收到，这就处理。')
    expect(second.text()).toContain('已深度思考 (耗时')
    second.unmount()
  })

  it('已完成对话刷新后完整恢复，且不会重复创建会话或重连', async () => {
    const first = await mountView()
    await first.find('textarea').setValue('继续刚才的话题')
    await first.find('.send-btn').trigger('click')
    await flushPromises()
    emitStream({ event_type: 'message/delta', payload: { text: '这是最终回答' } })
    emitStream({ event_type: 'run/end', payload: {} })
    await flushPromises()
    first.unmount()

    const second = await mountView()
    expect(second.text()).toContain('继续刚才的话题')
    expect(second.text()).toContain('这是最终回答')
    expect(chatApi.createSession).toHaveBeenCalledTimes(1)
    expect(MockEventSource.instances).toHaveLength(1)
    second.unmount()
  })

  it('执行轨迹抽屉渲染真实结构，点踩收集原因，清除对话删除会话', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true })
    vi.stubGlobal('fetch', fetchMock)

    const wrapper = await mountView()
    await wrapper.find('textarea').setValue('请检查告警')
    await wrapper.find('.send-btn').trigger('click')
    await flushPromises()

    emitStream({ event_type: 'message/delta', payload: { text: '正在检查。' } })
    emitStream({ event_type: 'run/end', payload: {} })
    await flushPromises()

    const actionButtons = wrapper.findAll('.ai-actions button')
    expect(actionButtons.length).toBe(4)
    await actionButtons[2].trigger('click')
    await flushPromises()
    expect(tracesApi.getRunTrajectory).toHaveBeenCalledWith('run_1')
    expect(document.body.textContent).toContain('第 1 轮')
    expect(document.body.textContent).toContain('调用 kb_search')

    await actionButtons[1].trigger('click')
    await nextTick()
    expect(document.body.textContent).toContain('告诉我们哪里不满意')
    const submit = Array.from(document.body.querySelectorAll('button')).find((item) =>
      item.textContent?.includes('提交反馈')
    )
    expect(submit).toBeTruthy()
    submit!.click()
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const body = JSON.parse(String(fetchMock.mock.calls[0][1]?.body))
    expect(body.rating).toBe(-1)

    await wrapper.find('.clear-btn').trigger('click')
    await flushPromises()
    expect(chatApi.deleteSession).toHaveBeenCalledWith('s1')
    expect(wrapper.findAll('.msg-row')).toHaveLength(0)
    expect(wrapper.text()).toContain('我是您的「小维」，已就绪')
    wrapper.unmount()
  })
})
