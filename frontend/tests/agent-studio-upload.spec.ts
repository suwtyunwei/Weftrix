import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import AgentStudioView from '@/views/agents/AgentStudioView.vue'
import { useAgentStudio } from '@/composables/agentStudio'

const agentsApi = vi.hoisted(() => ({
  getAgentCatalog: vi.fn(),
  generateAgent: vi.fn(),
  generateAgentFromFiles: vi.fn(),
  createAgent: vi.fn(),
  cancelAgentGeneration: vi.fn()
}))

const chatApi = vi.hoisted(() => ({ createSession: vi.fn() }))
const modelsApi = vi.hoisted(() => ({ listModels: vi.fn() }))
const routerPush = vi.hoisted(() => vi.fn())

vi.mock('@/api/agents', () => agentsApi)
vi.mock('@/api/chat', () => chatApi)
vi.mock('@/api/models', () => modelsApi)
vi.mock('vue-router', () => ({ useRouter: () => ({ push: routerPush }) }))

const BASE_CONFIG = {
  name: '知识库助手',
  description: '',
  system_prompt: '你是知识库助手',
  mode: 'standard',
  mcp_server_ids: [],
  plugin_ids: [],
  skill_ids: [],
  kb_dataset_id: null,
  kb_dataset_name: '',
  suggest_enabled: false,
  citation_enabled: false,
  model_config_id: null,
  workflow: [],
  tool_plan: []
}

function pasteFile(element: Element, file: File) {
  const clipboard = {
    items: [{ kind: 'file', getAsFile: () => file }],
    files: [file]
  }
  const event = new Event('paste', { bubbles: true, cancelable: true })
  Object.defineProperty(event, 'clipboardData', { value: clipboard })
  element.dispatchEvent(event)
}

/** 点击「一键生成」后，确认底部一句话确认抽屉并继续生成 */
async function clickGenerateAndConfirm(wrapper: ReturnType<typeof mount>, confirm = true) {
  await wrapper.find('.gen-btn').trigger('click')
  await nextTick()
  const dock = document.body.querySelector('.confirm-dock')
  expect(dock).toBeTruthy()
  if (confirm) {
    const primary = document.body.querySelector('.confirm-primary') as HTMLElement
    expect(primary).toBeTruthy()
    primary.click()
    await nextTick()
  }
  await flushPromises()
}

describe('AgentStudio · 附件粘贴与生成', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAgentStudio().resetAll()
    useAgentStudio().prompt.value = ''
    agentsApi.getAgentCatalog.mockResolvedValue({
      data: { mcp: [], plugins: [], skills: [], datasets: [], appearance: {} }
    })
    modelsApi.listModels.mockResolvedValue({
      data: [
        { id: 'm-default', name: 'Qwen3 默认', model: 'qwen3-27b', is_active: true },
        { id: 'm-deepseek', name: 'DeepSeek', model: 'deepseek-chat', is_active: false }
      ]
    })
    agentsApi.generateAgentFromFiles.mockResolvedValue({
      data: {
        config: {
          name: '附件助手',
          description: '',
          system_prompt: '你是附件助手',
          mode: 'standard',
          mcp_server_ids: [],
          plugin_ids: [],
          skill_ids: [],
          kb_dataset_id: null,
          kb_dataset_name: '',
          suggest_enabled: false,
          citation_enabled: false,
          workflow: [],
          tool_plan: []
        },
        warnings: ['已解析附件：需求.md']
      }
    })
  })

  afterEach(() => {
    useAgentStudio().resetAll()
    useAgentStudio().prompt.value = ''
  })

  it('粘贴文件后出现附件卡片，可移除', async () => {
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    const file = new File(['# 需求\n构建一个运维助手'], '需求.md', {
      type: 'text/markdown'
    })
    pasteFile(wrapper.find('textarea').element, file)
    await nextTick()

    expect(wrapper.text()).toContain('需求.md')
    expect(wrapper.find('.attach-item').exists()).toBe(true)

    await wrapper.find('.attach-remove').trigger('click')
    await nextTick()
    expect(wrapper.find('.attach-item').exists()).toBe(false)
    wrapper.unmount()
  })

  it('带附件点击生成会调用文件上传接口', async () => {
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    const file = new File(['# 需求\n构建一个运维助手'], '需求.md', {
      type: 'text/markdown'
    })
    pasteFile(wrapper.find('textarea').element, file)
    await nextTick()

    await wrapper.find('textarea').setValue('按附件生成一个运维助手')
    await clickGenerateAndConfirm(wrapper)

    expect(agentsApi.generateAgentFromFiles).toHaveBeenCalledWith(
      '按附件生成一个运维助手',
      [file]
    )
    expect(agentsApi.generateAgent).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('模型选择位于一键生成左侧，且不再提供添加附件按钮', async () => {
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    const actions = wrapper.find('.gen-actions')
    expect(actions.exists()).toBe(true)
    expect(actions.find('.model-pill .model-select').exists()).toBe(true)
    expect(actions.find('.gen-btn').exists()).toBe(true)
    // 选择器在按钮之前渲染
    const html = actions.html()
    expect(html.indexOf('model-select')).toBeLessThan(html.indexOf('gen-btn'))
    expect(wrapper.text()).not.toContain('添加附件')
    wrapper.unmount()
  })

  it('创建成功后只展示整页成功状态，不再保留生成区', async () => {
    const studio = useAgentStudio()
    studio.stage.value = 'created'
    studio.created.value = {
      preset_id: 'p1',
      deployment: {
        agent_id: 'agent_1',
        preset_id: 'p1',
        name: '知识库助手',
        description: '基于知识库回答问题的助手',
        enabled: true,
        api_key: 'wxk_test',
        widget_token: 'wwd_test',
        appearance: { icon: '🤖' },
        allowed_origins: [],
        call_count: 0,
        message_count: 0,
        last_used_at: null,
        created_at: null,
        created_by: 'admin',
        preset_name: '知识库助手',
        preset_mode: 'standard',
        preset_kb_name: '产品知识库'
      }
    } as never

    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    expect(wrapper.find('.studio-hero').exists()).toBe(false)
    expect(wrapper.find('.success-card').exists()).toBe(true)
    expect(wrapper.text()).toContain('智能体创建成功')
    expect(wrapper.text()).not.toContain('一句话，生成可发布的智能体')
    wrapper.unmount()
  })

  it('选择模型后生成请求会携带 model_config_id', async () => {
    agentsApi.generateAgent.mockResolvedValue({
      data: { config: { ...BASE_CONFIG }, warnings: [] }
    })

    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    useAgentStudio().modelId.value = 'm-deepseek'
    await wrapper.find('textarea').setValue('创建一个知识库助手')
    await clickGenerateAndConfirm(wrapper)

    expect(agentsApi.generateAgent).toHaveBeenCalledWith(
      '创建一个知识库助手',
      'm-deepseek'
    )
    wrapper.unmount()
  })
})

const CAPABILITY_CATALOG = {
  mcp: [],
  plugins: [
    { id: 'p-logistics', name: '物流查询插件', kind: 'http', description: '', enabled: true },
    { id: 'p-excel', name: 'Excel 解析插件', kind: 'file', description: '', enabled: true },
    {
      id: 'p-office',
      name: 'Office 文档工具',
      kind: 'tool',
      description: '生成与读取 Word、Excel、PPT 等办公文档',
      enabled: true
    }
  ],
  skills: [
    { id: 's-trend', name: '趋势分析技能', description: '', enabled: true },
    { id: 's-cs', name: '客服话术技能', description: '', enabled: true }
  ],
  datasets: [
    { id: 'own:kb-cs', name: '客服知识库', description: '', enabled: true }
  ],
  appearance: {}
}

describe('AgentStudio · 能力预判与一句话确认', () => {
  beforeEach(async () => {
    vi.clearAllMocks()
    const studio = useAgentStudio()
    studio.resetAll()
    // 等待上一用例可能残留的异步流程落定，再注入能力目录
    await flushPromises()
    studio.catalog.value = CAPABILITY_CATALOG as never
    modelsApi.listModels.mockResolvedValue({ data: [] })
    agentsApi.generateAgent.mockResolvedValue({
      data: {
        config: { ...BASE_CONFIG, name: '物流客服助手' },
        warnings: []
      }
    })
  })

  afterEach(() => {
    const studio = useAgentStudio()
    studio.resetAll()
    studio.catalog.value = null
  })

  it('输入物流客服需求并失焦后浮现预判胶囊标签', async () => {
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    await wrapper
      .find('textarea')
      .setValue('帮我做个查询物流的客服，需要分析订单趋势并查客服知识库')
    await wrapper.find('textarea').trigger('blur')
    await nextTick()

    const bar = wrapper.find('.cap-bar')
    expect(bar.exists()).toBe(true)
    expect(bar.text()).toContain('AI 能力预判')
    expect(bar.text()).toContain('已预选：物流查询插件')
    expect(bar.text()).toContain('已预选：客服知识库')
    expect(wrapper.findAll('.cap-tag').length).toBeGreaterThanOrEqual(2)
    wrapper.unmount()
  })

  it('Excel 需求可通过插件描述预选 Office 文档工具', async () => {
    useAgentStudio().catalog.value = {
      ...CAPABILITY_CATALOG,
      plugins: CAPABILITY_CATALOG.plugins.filter((item) => item.id === 'p-office')
    } as never
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    await wrapper.find('textarea').setValue('帮我做一个分析 Excel 销售报表的助手')
    await wrapper.find('textarea').trigger('blur')
    await nextTick()

    expect(wrapper.find('.cap-bar').text()).toContain('已预选：Office 文档工具')
    expect(wrapper.find('.cap-gap').exists()).toBe(false)
    wrapper.unmount()
  })

  it('点击生成先弹出底部一句话确认，确认后才请求接口并进入进度条', async () => {
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    await wrapper
      .find('textarea')
      .setValue('帮我做个查询物流的客服，需要分析订单趋势并查客服知识库')
    await wrapper.find('textarea').trigger('blur')
    await nextTick()

    await wrapper.find('.gen-btn').trigger('click')
    await nextTick()

    const dock = document.body.querySelector('.confirm-dock') as HTMLElement
    expect(dock).toBeTruthy()
    expect(dock.textContent).toContain('物流客服助手')
    expect(dock.textContent).toContain('是否立即生成')
    // 尚未确认时不应调用生成接口
    expect(agentsApi.generateAgent).not.toHaveBeenCalled()

    ;(document.body.querySelector('.confirm-primary') as HTMLElement).click()
    await nextTick()
    await flushPromises()

    expect(document.body.querySelector('.confirm-dock')).toBeFalsy()
    expect(useAgentStudio().stage.value).toBe('generating')
    expect(wrapper.find('.steps-card').exists()).toBe(true)
    expect(agentsApi.generateAgent).toHaveBeenCalledWith(
      '帮我做个查询物流的客服，需要分析订单趋势并查客服知识库',
      undefined,
      expect.objectContaining({
        plugin_ids: ['p-logistics'],
        kb_dataset_id: 'own:kb-cs'
      })
    )
    wrapper.unmount()
  })

  it('点击补充修改会把总结回填到原输入框', async () => {
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    const original = '帮我做个查询物流的客服，需要分析订单趋势并查客服知识库'
    await wrapper.find('textarea').setValue(original)
    await wrapper.find('textarea').trigger('blur')
    await nextTick()

    await wrapper.find('.gen-btn').trigger('click')
    await nextTick()

    ;(document.body.querySelector('.confirm-ghost') as HTMLElement).click()
    await nextTick()

    const value = useAgentStudio().prompt.value
    expect(value).toContain('物流客服助手')
    expect(value).toContain('物流查询插件')
    expect(value).toContain(`原始需求：${original}`)
    expect(document.body.querySelector('.confirm-dock')).toBeFalsy()
    wrapper.unmount()
  })

  it('移除预选标签后不再把该能力作为强制能力传入', async () => {
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    await wrapper.find('textarea').setValue('帮我做个查询物流的客服')
    await wrapper.find('textarea').trigger('blur')
    await nextTick()

    const pluginTag = wrapper.findAll('.cap-tag').find((item) =>
      item.text().includes('物流查询插件')
    )
    expect(pluginTag).toBeTruthy()
    await pluginTag!.find('.cap-x').trigger('click')
    await nextTick()
    expect(wrapper.text()).not.toContain('物流查询插件')

    await clickGenerateAndConfirm(wrapper)

    const preset = agentsApi.generateAgent.mock.calls[0]?.[2] || {}
    expect(preset.plugin_ids || []).not.toContain('p-logistics')
    expect(preset.skill_ids || []).toContain('s-trend')
    wrapper.unmount()
  })

  it('缺少关键插件时给出缺口提示但不中断生成', async () => {
    useAgentStudio().catalog.value = { ...CAPABILITY_CATALOG, plugins: [] } as never
    const wrapper = mount(AgentStudioView, { global: { plugins: [ElementPlus] } })
    await flushPromises()

    await wrapper.find('textarea').setValue('帮我做一个查询天气的助手')
    await wrapper.find('textarea').trigger('blur')
    await nextTick()

    expect(wrapper.find('.cap-gap').exists()).toBe(true)
    expect(wrapper.text()).toContain('未找到天气查询插件')

    await clickGenerateAndConfirm(wrapper)

    expect(agentsApi.generateAgent).toHaveBeenCalled()
    expect(useAgentStudio().stage.value).toBe('generating')
    expect(wrapper.find('.step-warn-text').exists()).toBe(true)
    expect(wrapper.find('.step-warn-text').text()).toContain('未找到天气查询插件')
    wrapper.unmount()
  })
})
