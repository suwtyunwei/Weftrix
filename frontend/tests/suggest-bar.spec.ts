import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import SuggestBar from '@/views/chat/components/SuggestBar.vue'

const suggestApi = vi.hoisted(() => ({
  getSuggestQuestions: vi.fn()
}))

const webSearchApi = vi.hoisted(() => ({
  getWebSearchStatus: vi.fn()
}))

vi.mock('@/api/suggest', () => suggestApi)
// ChatInput 挂载时会查询联网搜索状态，mock 避免真实请求挂起
vi.mock('@/api/webSearch', () => webSearchApi)

const QUESTIONS = {
  data: {
    enabled: true,
    kb_name: '运维FAQ',
    items: [
      { question: '生产环境第一条故障处置流程是什么？', source: 'qa' },
      { question: '《MySQL 运维手册》主要讲了什么？', source: 'doc' }
    ]
  }
}

function mountBar(sessionId: string | null = 's1') {
  return mount(SuggestBar, {
    props: { sessionId },
    global: { plugins: [ElementPlus] }
  })
}

describe('SuggestBar · 对话问题推荐', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
  })

  it('开启且有推荐时渲染问题条，点击问题触发 select', async () => {
    suggestApi.getSuggestQuestions.mockResolvedValue(QUESTIONS)
    const wrapper = mountBar()
    await flushPromises()

    expect(wrapper.find('[data-testid="suggest-bar"]').exists()).toBe(true)
    const chips = wrapper.findAll('[data-testid="suggest-chip"]')
    expect(chips).toHaveLength(2)
    expect(chips[0].text()).toContain('故障处置流程')

    await chips[0].trigger('click')
    expect(wrapper.emitted('select')).toHaveLength(1)
    expect(wrapper.emitted('select')![0][0]).toBe(QUESTIONS.data.items[0].question)
  })

  it('点击刷新按钮以 refresh=true 换一批', async () => {
    suggestApi.getSuggestQuestions.mockResolvedValue(QUESTIONS)
    const wrapper = mountBar()
    await flushPromises()
    expect(suggestApi.getSuggestQuestions).toHaveBeenLastCalledWith('s1', false)

    await wrapper.find('[data-testid="suggest-refresh"]').trigger('click')
    await flushPromises()
    expect(suggestApi.getSuggestQuestions).toHaveBeenLastCalledWith('s1', true)
  })

  it('开关关闭或知识库无内容时整体隐藏', async () => {
    suggestApi.getSuggestQuestions.mockResolvedValue({
      data: { enabled: false, kb_name: null, items: [] }
    })
    const wrapper = mountBar()
    await flushPromises()
    expect(wrapper.find('[data-testid="suggest-bar"]').exists()).toBe(false)
  })

  it('接口失败时静默隐藏，不影响正常对话', async () => {
    suggestApi.getSuggestQuestions.mockRejectedValue(new Error('network'))
    const wrapper = mountBar()
    await flushPromises()
    expect(wrapper.find('[data-testid="suggest-bar"]').exists()).toBe(false)
  })

  it('未进入会话（sessionId 为空）时不请求也不展示', async () => {
    suggestApi.getSuggestQuestions.mockResolvedValue(QUESTIONS)
    mountBar(null)
    await flushPromises()
    expect(suggestApi.getSuggestQuestions).not.toHaveBeenCalled()
  })

  it('切换会话后重新拉取推荐', async () => {
    suggestApi.getSuggestQuestions.mockResolvedValue(QUESTIONS)
    const wrapper = mountBar('s1')
    await flushPromises()

    await wrapper.setProps({ sessionId: 's2' })
    await flushPromises()
    expect(suggestApi.getSuggestQuestions).toHaveBeenLastCalledWith('s2', false)
  })
})

describe('ChatInput · 推荐问题填入输入框', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
    webSearchApi.getWebSearchStatus.mockResolvedValue({
      data: { enabled: false, provider: 'duckduckgo', provider_label: 'DuckDuckGo', configured: true, max_results: 5 }
    })
  })

  it('setText 填入文本但不自动发送', async () => {
    const { default: ChatInput } = await import('@/views/chat/components/ChatInput.vue')
    const wrapper = mount(ChatInput, {
      props: { sending: false, agentAllowed: true },
      global: { plugins: [ElementPlus] }
    })

    ;(wrapper.vm as any).setText('推荐的问题文本')
    await flushPromises()

    const textarea = wrapper.find('textarea')
    expect((textarea.element as HTMLTextAreaElement).value).toBe('推荐的问题文本')
    expect(wrapper.emitted('send')).toBeUndefined()
  })

  it('sendText 填入文本并立即触发 send', async () => {
    const { default: ChatInput } = await import('@/views/chat/components/ChatInput.vue')
    const wrapper = mount(ChatInput, {
      props: { sending: false, agentAllowed: true },
      global: { plugins: [ElementPlus] }
    })

    ;(wrapper.vm as any).sendText('推荐的问题文本')
    await flushPromises()

    const emitted = wrapper.emitted('send')
    expect(emitted).toHaveLength(1)
    expect((emitted![0][0] as { text: string }).text).toBe('推荐的问题文本')
    // 发送后输入区清空
    const textarea = wrapper.find('textarea')
    expect((textarea.element as HTMLTextAreaElement).value).toBe('')
  })

  it('sending 中 sendText 不重复发送', async () => {
    const { default: ChatInput } = await import('@/views/chat/components/ChatInput.vue')
    const wrapper = mount(ChatInput, {
      props: { sending: true, agentAllowed: true },
      global: { plugins: [ElementPlus] }
    })

    ;(wrapper.vm as any).sendText('推荐的问题文本')
    await flushPromises()

    expect(wrapper.emitted('send')).toBeUndefined()
  })
})
