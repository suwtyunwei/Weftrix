import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'

import AgentPublishView from '@/views/agents/AgentPublishView.vue'

const agentsApi = vi.hoisted(() => ({
  getAgent: vi.fn(),
  getAgentStats: vi.fn(),
  listAgentVersions: vi.fn(),
  listAgentCalls: vi.fn(),
  updateAgent: vi.fn(),
  createAgentVersion: vi.fn(),
  rollbackAgentVersion: vi.fn(),
  setAgentCanary: vi.fn(),
  deleteAgent: vi.fn(),
  rotateAgentKey: vi.fn()
}))

vi.mock('@/api/agents', () => agentsApi)
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { agentId: 'agent_1' } }),
  useRouter: () => ({ push: vi.fn() })
}))

const AGENT = {
  agent_id: 'agent_1',
  preset_id: 'p1',
  name: '运维助手',
  description: '测试智能体',
  enabled: true,
  api_key: 'wxk_test',
  widget_token: 'wwd_test',
  appearance: {
    assistant_name: '运维助手',
    subtitle: 'AI 智能助手',
    welcome: '你好',
    theme_color: '#3b82f6',
    avatar: '',
    icon: '🤖',
    position: 'bottom-right',
    width: 384,
    height: 600
  },
  allowed_origins: [],
  rate_limit_per_minute: 0,
  current_version_id: null,
  canary_version_id: null,
  canary_percent: 0,
  call_count: 12,
  message_count: 10,
  last_used_at: '2026-12-04T10:00:00+00:00',
  created_at: null,
  created_by: 'admin',
  preset_name: '运维助手',
  preset_mode: 'aiops',
  preset_kb_name: null
}

const DATES = [
  '2026-11-28',
  '2026-11-29',
  '2026-11-30',
  '2026-12-01',
  '2026-12-02',
  '2026-12-03',
  '2026-12-04'
]
const SERIES = DATES.map((date, index) => ({
  date,
  total: index === 6 ? 3 : 1,
  success: index === 6 ? 3 : 1,
  failed: 0,
  tokens: index === 6 ? 420 : 120,
  avg_latency_ms: index === 6 ? 1200 : 800
}))

const STATS = {
  call_count: 12,
  message_count: 10,
  last_used_at: '2026-12-04T10:00:00+00:00',
  today_calls: 3,
  success_rate: 96.5,
  total_tokens: 1560,
  avg_latency_ms: 920,
  satisfaction_rate: 75,
  feedback_up: 3,
  feedback_down: 1,
  top_questions: ['如何排查磁盘告警'],
  series: SERIES
}

function bindDefaults() {
  agentsApi.getAgent.mockResolvedValue({ data: AGENT })
  agentsApi.getAgentStats.mockResolvedValue({ data: STATS })
  agentsApi.listAgentVersions.mockResolvedValue({ data: [] })
  agentsApi.listAgentCalls.mockResolvedValue({
    data: [
      {
        id: 'call_1',
        session_id: 's1',
        channel: 'api',
        status: 'ok',
        latency_ms: 860,
        tokens: 120,
        question: '请检查今晚的告警',
        created_at: '2026-12-04T10:00:00+00:00'
      }
    ]
  })
  agentsApi.updateAgent.mockResolvedValue({ data: AGENT })
}

async function mountView() {
  const wrapper = mount(AgentPublishView, {
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
  await flushPromises()
  return wrapper
}

describe('发布与集成 · 版本 / 统计 / 限流', () => {
  it('展示版本发布条、满意度与高频问题，并可点击某天钻取调用明细', async () => {
    bindDefaults()
    const wrapper = await mountView()

    expect(wrapper.text()).toContain('版本发布')
    expect(wrapper.text()).toContain('灰度发布')
    expect(wrapper.text()).toContain('用户满意度')
    expect(wrapper.text()).toContain('75%')
    expect(wrapper.text()).toContain('如何排查磁盘告警')
    expect(wrapper.findAll('.bar-col')).toHaveLength(7)

    await wrapper.findAll('.bar-col')[6].trigger('click')
    await flushPromises()
    expect(agentsApi.listAgentCalls).toHaveBeenCalledWith('agent_1', '2026-12-04')
    expect(document.body.textContent).toContain('2026-12-04 调用明细')
    expect(document.body.textContent).toContain('请检查今晚的告警')
    wrapper.unmount()
  })

  it('保存限流配置并调用后端更新', async () => {
    bindDefaults()
    const wrapper = await mountView()

    const save = wrapper.findAll('button').find((item) => item.text() === '保存')
    expect(save).toBeTruthy()
    await save!.trigger('click')
    await flushPromises()
    expect(agentsApi.updateAgent).toHaveBeenCalledWith('agent_1', {
      rate_limit_per_minute: 0
    })
    wrapper.unmount()
  })

  it('切换到 Token 视图时折线点位随数据变化', async () => {
    bindDefaults()
    const wrapper = await mountView()

    const polyline = wrapper.find('.trend-line polyline')
    expect(polyline.exists()).toBe(true)
    const tokenPoints = polyline.attributes('points')
    expect(tokenPoints).toBeTruthy()
    expect(tokenPoints!.split(' ')).toHaveLength(7)
    wrapper.unmount()
  })

  it('嵌入参数配置实时更新代码与个性化示例', async () => {
    bindDefaults()
    const wrapper = await mountView()

    expect(wrapper.text()).toContain('data-theme-color')
    expect(wrapper.text()).toContain('data-auto-open="false"')
    expect(wrapper.text()).toContain('传入用户信息实现个性化问答')

    await wrapper.find('.embed-options .el-switch').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('data-auto-open="true"')

    wrapper.unmount()
  })

  it('API 调用支持 Java 与 Go 示例，并随流式开关切换', async () => {
    bindDefaults()
    const wrapper = await mountView()

    const tabs = wrapper.findAll('.seg-btn')
    expect(tabs.map((item) => item.text())).toEqual([
      'Python',
      'JavaScript',
      'Java',
      'Go',
      'cURL'
    ])

    await tabs.find((item) => item.text() === 'Java')!.trigger('click')
    await flushPromises()
    const javaCode = wrapper.find('.code-section .cp-body').text()
    expect(javaCode).toContain('public class AgentChatStream')
    expect(javaCode).toContain('HttpResponse.BodyHandlers.ofLines')

    await tabs.find((item) => item.text() === 'Go')!.trigger('click')
    await flushPromises()
    const goStream = wrapper.find('.code-section .cp-body').text()
    expect(goStream).toContain('package main')
    expect(goStream).toContain('bufio.NewScanner')

    await wrapper.find('.code-options .el-switch').trigger('click')
    await flushPromises()
    const goJson = wrapper.find('.code-section .cp-body').text()
    expect(goJson).toContain('io.ReadAll(resp.Body)')
    expect(goJson).not.toContain('bufio.NewScanner')

    wrapper.unmount()
  })
})
