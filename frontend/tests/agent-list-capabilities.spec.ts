import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElDropdown, ElSelect } from 'element-plus'

import AgentListView from '@/views/agents/AgentListView.vue'

const agentsApi = vi.hoisted(() => ({
  listAgents: vi.fn(),
  getAgent: vi.fn(),
  getAgentCatalog: vi.fn(),
  updateAgent: vi.fn(),
  deleteAgent: vi.fn(),
  cloneAgent: vi.fn()
}))
const presetsApi = vi.hoisted(() => ({ listPresets: vi.fn() }))
const mcpApi = vi.hoisted(() => ({
  listMcpServers: vi.fn(),
  listMcpServerTools: vi.fn()
}))
const modelsApi = vi.hoisted(() => ({ listModels: vi.fn() }))
const chatApi = vi.hoisted(() => ({ createSession: vi.fn() }))

vi.mock('@/api/agents', () => agentsApi)
vi.mock('@/api/presets', () => presetsApi)
vi.mock('@/api/mcp', () => mcpApi)
vi.mock('@/api/models', () => modelsApi)
vi.mock('@/api/chat', () => chatApi)
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

const AGENT = {
  agent_id: 'agent_1',
  preset_id: 'p1',
  name: 'RAGFlow 知识库问答',
  description: '基于 RAGFlow 的知识库助手',
  enabled: true,
  api_key: 'wxk_test',
  widget_token: 'wwd_test',
  appearance: {},
  allowed_origins: [],
  call_count: 3,
  message_count: 8,
  last_used_at: null,
  created_at: null,
  created_by: 'admin',
  preset_name: 'RAGFlow 知识库问答',
  preset_mode: 'standard',
  preset_kb_name: 'RAGFlow 知识库'
}

const PRESET = {
  id: 'p1',
  name: 'RAGFlow 知识库问答',
  description: '基于 RAGFlow 的知识库助手',
  system_prompt: '你是知识库助手',
  mode: 'standard',
  mcp_server_ids: ['s1'],
  plugin_ids: ['pl1'],
  skill_ids: ['sk1'],
  kb_dataset_id: 'kb1',
  kb_dataset_name: 'RAGFlow 知识库',
  citation_enabled: true,
  suggest_enabled: false,
  model_config_id: 'm1',
  is_active: false
}

function bindDefaults() {
  agentsApi.listAgents.mockResolvedValue({ data: [AGENT] })
  agentsApi.getAgent.mockResolvedValue({ data: AGENT })
  agentsApi.getAgentCatalog.mockResolvedValue({
    data: {
      mcp: [{ id: 's1', name: 'ragflow', enabled: true, transport: 'streamable-http' }],
      plugins: [{ id: 'pl1', name: '多Agent协作', enabled: true, kind: 'tool' }],
      skills: [{ id: 'sk1', name: '故障排查', enabled: true }],
      datasets: [{ id: 'kb1', name: 'RAGFlow 知识库', enabled: true }],
      appearance: {}
    }
  })
  presetsApi.listPresets.mockResolvedValue({ data: [PRESET] })
  modelsApi.listModels.mockResolvedValue({
    data: [
      {
        id: 'm1',
        name: 'DeepSeek',
        provider: 'deepseek',
        model: 'deepseek-chat',
        base_url: null,
        api_key: null,
        reasoning_effort: null,
        max_tokens: null,
        is_active: true
      }
    ]
  })
  mcpApi.listMcpServers.mockResolvedValue({
    data: [
      {
        id: 's1',
        name: 'ragflow',
        transport: 'streamable-http',
        command: null,
        args: null,
        env: null,
        url: 'http://10.100.80.62/mcp',
        headers: { Authorization: 'Bearer token' },
        enabled: true,
        created_at: '2026-12-04T00:00:00+00:00'
      }
    ]
  })
  mcpApi.listMcpServerTools.mockResolvedValue({
    data: {
      tools: [
        {
          server: 'ragflow',
          name: 'retrieve',
          full_name: 'ragflow__retrieve',
          description: '检索知识库'
        }
      ],
      error: null
    }
  })
}

async function mountView() {
  const wrapper = mount(AgentListView, {
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
  await flushPromises()
  return wrapper
}

async function openEdit(wrapper: Awaited<ReturnType<typeof mountView>>) {
  const button = wrapper.findAll('button').find((item) => item.text().includes('编辑'))
  expect(button).toBeTruthy()
  await button!.trigger('click')
  await flushPromises()
  await flushPromises()
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('我的智能体 · 编辑弹窗展示已绑定能力', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    bindDefaults()
  })

  it('展示 MCP 服务及其工具、插件、技能、知识库与运行模型', async () => {
    const wrapper = await mountView()
    await openEdit(wrapper)

    const text = document.body.textContent || ''
    expect(text).toContain('已绑定的平台能力')
    // MCP 服务与工具
    expect(text).toContain('ragflow')
    expect(text).toContain('http://10.100.80.62/mcp')
    expect(text).toContain('retrieve')
    expect(mcpApi.listMcpServerTools).toHaveBeenCalledWith('s1', true)
    // 插件 / 技能 / 知识库 / 模型
    expect(text).toContain('多Agent协作')
    expect(text).toContain('故障排查')
    expect(text).toContain('RAGFlow 知识库')
    expect(text).toContain('DeepSeek · deepseek-chat')

    wrapper.unmount()
  })

  it('可直接修改 MCP、插件、技能、知识库与运行模型并保存', async () => {
    agentsApi.updateAgent.mockResolvedValue({ data: AGENT })
    agentsApi.getAgentCatalog.mockResolvedValue({
      data: {
        mcp: [
          { id: 's1', name: 'ragflow', enabled: true, transport: 'streamable-http' },
          { id: 's2', name: 'prometheus', enabled: true, transport: 'streamable-http' }
        ],
        plugins: [
          { id: 'pl1', name: '多Agent协作', enabled: true, kind: 'tool' },
          { id: 'pl2', name: '联网搜索', enabled: true, kind: 'prompt' }
        ],
        skills: [
          { id: 'sk1', name: '故障排查', enabled: true },
          { id: 'sk2', name: '日志分析', enabled: true }
        ],
        datasets: [
          { id: 'kb1', name: 'RAGFlow 知识库', enabled: true },
          { id: 'kb2', name: '运维知识库', enabled: true }
        ],
        appearance: {}
      }
    })
    mcpApi.listMcpServers.mockResolvedValue({
      data: [
        {
          id: 's1',
          name: 'ragflow',
          transport: 'streamable-http',
          command: null,
          args: null,
          env: null,
          url: 'http://10.100.80.62/mcp',
          headers: {},
          enabled: true,
          created_at: '2026-12-04T00:00:00+00:00'
        },
        {
          id: 's2',
          name: 'prometheus',
          transport: 'streamable-http',
          command: null,
          args: null,
          env: null,
          url: 'http://10.100.80.33:8080/mcp',
          headers: {},
          enabled: true,
          created_at: '2026-12-04T00:00:00+00:00'
        }
      ]
    })
    modelsApi.listModels.mockResolvedValue({
      data: [
        {
          id: 'm1',
          name: 'DeepSeek',
          provider: 'deepseek',
          model: 'deepseek-chat',
          base_url: null,
          api_key: null,
          reasoning_effort: null,
          max_tokens: null,
          is_active: true
        },
        {
          id: 'm2',
          name: 'Qwen3',
          provider: 'qwen',
          model: 'qwen3-27b',
          base_url: null,
          api_key: null,
          reasoning_effort: null,
          max_tokens: null,
          is_active: false
        }
      ]
    })

    const wrapper = await mountView()
    await openEdit(wrapper)

    const selects = wrapper.findAllComponents(ElSelect)
    const pick = (className: string) => {
      const hit = selects.find((item) => item.classes().includes(className))
      expect(hit).toBeTruthy()
      return hit!
    }

    pick('cap-select--plugin').vm.$emit('update:modelValue', ['pl2'])
    pick('cap-select--skill').vm.$emit('update:modelValue', ['sk2'])
    pick('cap-select--kb').vm.$emit('update:modelValue', 'kb2')
    pick('cap-select--model').vm.$emit('update:modelValue', 'm2')
    const mcpSelect = pick('cap-select--mcp')
    mcpSelect.vm.$emit('update:modelValue', ['s2'])
    mcpSelect.vm.$emit('change', ['s2'])
    await flushPromises()

    const save = wrapper.findAll('button').find((item) => item.text() === '保存')
    expect(save).toBeTruthy()
    await save!.trigger('click')
    await flushPromises()

    expect(agentsApi.updateAgent).toHaveBeenCalledWith(
      'agent_1',
      expect.objectContaining({
        mcp_server_ids: ['s2'],
        plugin_ids: ['pl2'],
        skill_ids: ['sk2'],
        kb_dataset_id: 'kb2',
        kb_dataset_name: '运维知识库',
        model_config_id: 'm2'
      })
    )
    wrapper.unmount()
  })

  it('卡片菜单支持一键克隆并进入副本配置', async () => {
    const cloned = {
      ...AGENT,
      agent_id: 'agent_2',
      preset_id: 'p2',
      name: 'RAGFlow 知识库问答-副本'
    }
    agentsApi.cloneAgent.mockResolvedValue({ data: cloned })
    agentsApi.getAgent.mockResolvedValue({ data: cloned })

    const wrapper = await mountView()
    const dropdown = wrapper.findComponent(ElDropdown)
    expect(dropdown.exists()).toBe(true)
    dropdown.vm.$emit('command', 'clone')
    await flushPromises()

    expect(agentsApi.cloneAgent).toHaveBeenCalledWith('agent_1')
    expect(agentsApi.getAgent).toHaveBeenCalledWith('agent_2')
    expect(document.body.textContent).toContain('RAGFlow 知识库问答-副本')
    wrapper.unmount()
  })

  it('未绑定能力时给出空状态提示', async () => {
    presetsApi.listPresets.mockResolvedValue({
      data: [
        {
          ...PRESET,
          mcp_server_ids: [],
          plugin_ids: [],
          skill_ids: [],
          kb_dataset_id: null,
          kb_dataset_name: null,
          model_config_id: null
        }
      ]
    })
    const wrapper = await mountView()
    await openEdit(wrapper)

    const text = document.body.textContent || ''
    expect(text).toContain('未绑定 MCP 服务')
    expect(text).toContain('未绑定插件')
    expect(text).toContain('未绑定技能')
    expect(text).toContain('未绑定知识库')
    expect(text).toContain('跟随平台默认')
    expect(mcpApi.listMcpServerTools).not.toHaveBeenCalled()

    wrapper.unmount()
  })
})
