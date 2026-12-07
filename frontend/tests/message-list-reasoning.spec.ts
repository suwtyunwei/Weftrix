import { mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { describe, expect, it } from 'vitest'

import MessageList from '@/views/chat/components/MessageList.vue'

function buildMessage(streaming: boolean) {
  return {
    id: 'msg-reasoning',
    role: 'assistant',
    streaming,
    time: '2026-12-06 07:05',
    content_blocks: [
      { type: 'reasoning', text: '先理解问题，再拆分步骤。' },
      { type: 'text', text: '' }
    ]
  } as any
}

function mountList(streaming: boolean) {
  return mount(MessageList, {
    props: {
      messages: [buildMessage(streaming)],
      sessionId: 'session-1',
      codingMode: false
    },
    global: { plugins: [ElementPlus] }
  })
}

describe('MessageList · 推理过程展示', () => {
  it('生成过程中默认展开推理面板', () => {
    const wrapper = mountList(true)
    expect(wrapper.find('.thinking-card').exists()).toBe(true)
    expect(wrapper.find('.thinking-card').classes()).toContain('expanded')
    expect(wrapper.find('.reasoning-text').text()).toContain('先理解问题')
  })

  it('回复结束后仍保留推理内容，点击可收起再展开', async () => {
    const wrapper = mountList(false)
    expect(wrapper.find('.thinking-card').classes()).toContain('expanded')

    await wrapper.find('.thinking-header').trigger('click')
    expect(wrapper.find('.thinking-card').classes()).not.toContain('expanded')

    await wrapper.find('.thinking-header').trigger('click')
    expect(wrapper.find('.thinking-card').classes()).toContain('expanded')
  })
})
