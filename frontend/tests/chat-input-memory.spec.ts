import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ChatInput from '@/views/chat/components/ChatInput.vue'

const memoryApi = vi.hoisted(() => ({
  createMemoryItem: vi.fn()
}))

vi.mock('@/api/memory', () => memoryApi)
vi.mock('@/api/webSearch', () => ({
  getWebSearchStatus: vi.fn().mockResolvedValue({
    data: {
      enabled: false,
      provider: 'duckduckgo',
      provider_label: 'DuckDuckGo',
      configured: true,
      max_results: 5
    }
  }),
  setWebSearchState: vi.fn()
}))

function mountInput() {
  return mount(ChatInput, {
    props: {
      sending: false,
      queued: 0,
      teamEnabled: false,
      teamTrigger: 'button',
      agentAllowed: true
    },
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
}

describe('ChatInput · 🧠+ 快捷添加记忆', () => {
  beforeEach(() => {
    localStorage.clear()
    document.body.innerHTML = ''
    memoryApi.createMemoryItem.mockReset()
  })

  it('输入内容后保存到记忆库并抛出 memory-created', async () => {
    memoryApi.createMemoryItem.mockResolvedValue({
      data: {
        id: 'mem_1',
        content: '我负责支付系统',
        category: 'fact',
        source: 'manual',
        hits: 0,
        created_at: '2026-12-05T00:00:00+00:00'
      }
    })
    const wrapper = mountInput()
    await flushPromises()

    await wrapper.find('[data-testid="memory-add"]').trigger('click')
    await flushPromises()

    const input = document.querySelector('.memory-add-panel input') as HTMLInputElement
    expect(input).toBeTruthy()
    input.value = '我负责支付系统'
    input.dispatchEvent(new Event('input'))
    await flushPromises()

    ;(document.querySelector('.memory-save') as HTMLButtonElement).click()
    await flushPromises()

    expect(memoryApi.createMemoryItem).toHaveBeenCalledWith('我负责支付系统', 'fact')
    const emitted = wrapper.emitted('memory-created') as any[]
    expect(emitted).toHaveLength(1)
    expect(emitted[0][0]).toMatchObject({ id: 'mem_1', content: '我负责支付系统' })
    expect(document.querySelector('.memory-add-success')?.textContent).toContain('已记住')

    wrapper.unmount()
  })

  it('空内容时保存按钮不可用', async () => {
    const wrapper = mountInput()
    await flushPromises()

    await wrapper.find('[data-testid="memory-add"]').trigger('click')
    await flushPromises()

    const save = document.querySelector('.memory-save') as HTMLButtonElement
    expect(save).toBeTruthy()
    expect(save.disabled).toBe(true)
    wrapper.unmount()
  })
})
