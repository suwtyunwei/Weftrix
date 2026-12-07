<template>
  <div class="page-container agent-list-page">
    <section class="list-head">
      <div class="head-text">
        <span class="head-badge"><el-icon><MagicStick /></el-icon> Agent Workspace</span>
        <h2>我的智能体</h2>
        <p>管理已创建的智能体，随时体验、编辑配置或发布到外部系统。</p>
      </div>
      <el-button type="primary" size="large" class="create-btn" @click="goCreate">
        <el-icon><Plus /></el-icon>
        一键生成智能体
      </el-button>
    </section>

    <section class="summary-row">
      <div class="summary-card">
        <span class="summary-icon"><el-icon><MagicStick /></el-icon></span>
        <div>
          <small>智能体总数</small>
          <strong>{{ agents.length }}</strong>
        </div>
      </div>
      <div class="summary-card">
        <span class="summary-icon summary-icon--green"><el-icon><Promotion /></el-icon></span>
        <div>
          <small>已发布</small>
          <strong>{{ publishedCount }}</strong>
        </div>
      </div>
      <div class="summary-card">
        <span class="summary-icon summary-icon--amber"><el-icon><DataAnalysis /></el-icon></span>
        <div>
          <small>累计调用</small>
          <strong>{{ totalCalls }}</strong>
        </div>
      </div>
      <div class="summary-card">
        <span class="summary-icon summary-icon--violet"><el-icon><ChatDotRound /></el-icon></span>
        <div>
          <small>有效对话</small>
          <strong>{{ totalMessages }}</strong>
        </div>
      </div>
    </section>

    <section class="toolbar">
      <el-input
        v-model="keyword"
        class="search"
        placeholder="搜索名称或 Agent ID"
        clearable
        :prefix-icon="Search"
      />
      <div class="seg">
        <button
          v-for="item in filters"
          :key="item.key"
          type="button"
          class="seg-btn"
          :class="{ active: filter === item.key }"
          @click="filter = item.key"
        >
          {{ item.label }}
          <span class="seg-count">{{ countOf(item.key) }}</span>
        </button>
      </div>
      <el-button class="refresh" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
    </section>

    <section v-loading="loading" class="agent-grid">
      <article
        v-for="agent in filteredAgents"
        :key="agent.agent_id"
        class="agent-card"
        :class="{ disabled: !agent.enabled }"
      >
        <header class="card-head">
          <span class="agent-avatar">
            <img v-if="agent.appearance?.avatar" :src="agent.appearance.avatar" alt="" />
            <span v-else>{{ agent.appearance?.icon || '🤖' }}</span>
          </span>
          <div class="card-title">
            <strong>{{ agent.name }}</strong>
            <small>{{ agent.agent_id }}</small>
          </div>
          <span class="status" :class="agent.enabled ? 'on' : 'off'">
            <i />{{ agent.enabled ? '已发布' : '已停用' }}
          </span>
        </header>

        <p class="card-desc">{{ agent.description || '暂无描述' }}</p>

        <div class="card-tags">
          <span class="tag tag--mode">{{ modeLabel(agent.preset_mode) }}</span>
          <span class="tag tag--creator" :title="`创建者：${agent.created_by || '未知用户'}`">
            <el-icon><User /></el-icon>
            {{ agent.created_by || '未知用户' }}
          </span>
          <span v-if="agent.preset_kb_name" class="tag">知识库 · {{ agent.preset_kb_name }}</span>
          <span class="tag">{{ fmtDate(agent.created_at) }} 创建</span>
        </div>

        <div class="card-metrics">
          <div>
            <strong>{{ agent.call_count }}</strong>
            <small>调用</small>
          </div>
          <div>
            <strong>{{ agent.message_count }}</strong>
            <small>对话</small>
          </div>
          <div class="metrics-right">
            <small>{{ agent.last_used_at ? `最近 ${fmtTime(agent.last_used_at)}` : '暂无调用' }}</small>
          </div>
        </div>

        <footer class="card-actions">
          <el-button type="primary" plain size="small" @click="goPublish(agent)">
            <el-icon><Promotion /></el-icon>
            发布与集成
          </el-button>
          <el-button size="small" @click="experience(agent)">
            <el-icon><ChatDotRound /></el-icon>
            体验
          </el-button>
          <el-button size="small" text @click="openEdit(agent)">
            <el-icon><EditPen /></el-icon>
            编辑
          </el-button>
          <el-dropdown trigger="click" @command="(cmd: string) => onCommand(cmd, agent)">
            <el-button size="small" text class="more-btn">
              <el-icon><MoreFilled /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="clone">
                  <el-icon><CopyDocument /></el-icon>
                  克隆副本（魔改）
                </el-dropdown-item>
                <el-dropdown-item command="toggle">
                  {{ agent.enabled ? '停用对外调用' : '启用对外调用' }}
                </el-dropdown-item>
                <el-dropdown-item command="delete" divided>吊销发布</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </footer>
      </article>

      <el-empty
        v-if="!loading && !filteredAgents.length"
        :description="agents.length ? '没有符合条件的智能体' : '还没有智能体，先用一句话生成一个吧'"
        :image-size="96"
      >
        <el-button v-if="!agents.length" type="primary" @click="goCreate">
          去一键生成
        </el-button>
      </el-empty>
    </section>

    <el-dialog v-model="editVisible" title="编辑智能体" width="min(1120px, 96vw)" top="5vh">
      <div v-if="editForm" class="edit-layout">
        <div class="edit-main">
          <el-form label-position="top">
            <el-form-item label="名称">
              <el-input v-model="editForm.name" maxlength="20" />
            </el-form-item>
            <el-form-item label="描述">
              <el-input v-model="editForm.description" maxlength="120" />
            </el-form-item>
            <el-form-item>
              <template #label>
                <div class="prompt-label">
                  <span>运行权限</span>
                  <span class="prompt-tip">决定体验与外部调用时允许执行的工具范围</span>
                </div>
              </template>
              <el-select v-model="editForm.access_mode" style="width: 100%">
                <el-option label="只读（仅查询，不可写入/执行）" value="readonly" />
                <el-option label="工作区内修改（推荐）" value="workspace" />
                <el-option label="完全访问（允许联网与终端，谨慎使用）" value="full" />
              </el-select>
              <p class="access-tip">{{ accessModeHint }}</p>
            </el-form-item>
            <el-form-item>
              <template #label>
                <div class="prompt-label">
                  <span>允许联网搜索</span>
                  <span class="prompt-tip">天气、资讯等实时信息需要开启</span>
                </div>
              </template>
              <el-switch v-model="editForm.web_search" />
              <p class="access-tip">
                开启后允许联网搜索与终端出网；工作区模式下即可查询天气等实时信息，无需切换到完全访问。
              </p>
            </el-form-item>
            <el-form-item class="prompt-form-item">
              <template #label>
                <div class="prompt-label">
                  <span>系统提示词</span>
                  <span class="prompt-tip">定义角色、目标、行为边界与输出格式</span>
                </div>
              </template>
              <PromptEditor
                v-model="editForm.system_prompt"
                placeholder="描述智能体的角色、目标、行为边界与输出格式…"
                @fullscreen="openPromptFullscreen"
              />
            </el-form-item>
          </el-form>
        </div>

        <aside class="cap-panel">
          <header class="cap-head">
            <span class="cap-head-icon"><el-icon><Connection /></el-icon></span>
            <div>
              <h4>已绑定的平台能力</h4>
              <p>该智能体运行时实际生效的 MCP、插件、技能与知识库</p>
            </div>
          </header>

          <div class="cap-stats">
            <span><strong>{{ boundMcps.length }}</strong>个 MCP</span>
            <span><strong>{{ boundToolCount }}</strong>个工具</span>
            <span><strong>{{ boundPlugins.length }}</strong>个插件</span>
            <span><strong>{{ boundSkills.length }}</strong>个技能</span>
          </div>

          <section class="cap-group">
            <div class="group-title">
              <el-icon><Connection /></el-icon>
              <span>MCP 服务</span>
              <small>{{ boundMcps.length }}</small>
            </div>
            <el-select
              v-model="editCaps.mcpIds"
              class="cap-select cap-select--mcp"
              multiple
              collapse-tags
              collapse-tags-tooltip
              clearable
              placeholder="不启用 MCP"
              @change="syncBoundMcps"
            >
              <el-option
                v-for="item in mcpServers"
                :key="item.id"
                :label="item.name"
                :value="item.id"
                :disabled="!item.enabled"
              />
            </el-select>
            <div v-if="boundMcps.length" class="mcp-list">
              <article v-for="item in boundMcps" :key="item.id" class="mcp-card">
                <div class="mcp-card-head">
                  <strong>{{ item.name }}</strong>
                  <span class="mcp-state" :class="item.enabled ? 'on' : 'off'">
                    {{ item.enabled ? '已启用' : '已停用' }}
                  </span>
                </div>
                <div class="mcp-url" :title="item.url">{{ item.url || '本地进程 (stdio)' }}</div>
                <div class="tool-area">
                  <span v-if="item.toolsLoading" class="tool-hint">
                    <el-icon class="spin"><Loading /></el-icon>
                    正在读取工具…
                  </span>
                  <template v-else-if="item.tools.length">
                    <span
                      v-for="tool in item.tools"
                      :key="tool.full_name || tool.name"
                      class="tool-chip"
                      :title="tool.description"
                    >
                      <el-icon><Tools /></el-icon>
                      {{ tool.name }}
                    </span>
                  </template>
                  <span v-else-if="item.toolsError" class="tool-hint tool-hint--error">
                    工具读取失败：{{ item.toolsError }}
                  </span>
                  <span v-else class="tool-hint">未发现可用工具</span>
                </div>
              </article>
            </div>
            <p v-else class="cap-empty">未绑定 MCP 服务</p>
          </section>

          <section class="cap-group">
            <div class="group-title">
              <el-icon><Box /></el-icon>
              <span>插件</span>
              <small>{{ boundPlugins.length }}</small>
            </div>
            <el-select
              v-model="editCaps.pluginIds"
              class="cap-select cap-select--plugin"
              multiple
              collapse-tags
              collapse-tags-tooltip
              clearable
              placeholder="不启用插件"
            >
              <el-option
                v-for="item in catalogPlugins"
                :key="item.id"
                :label="item.name"
                :value="item.id"
                :disabled="!item.enabled"
              >
                <span class="opt-name">{{ item.name }}</span>
                <span v-if="item.kind" class="opt-sub">
                  {{ item.kind === 'tool' ? '工具型' : '提示型' }}
                </span>
              </el-option>
            </el-select>
            <p v-if="!boundPlugins.length" class="cap-empty">未绑定插件</p>
          </section>

          <section class="cap-group">
            <div class="group-title">
              <el-icon><Reading /></el-icon>
              <span>技能</span>
              <small>{{ boundSkills.length }}</small>
            </div>
            <el-select
              v-model="editCaps.skillIds"
              class="cap-select cap-select--skill"
              multiple
              collapse-tags
              collapse-tags-tooltip
              clearable
              placeholder="不绑定技能"
            >
              <el-option
                v-for="item in catalogSkills"
                :key="item.id"
                :label="item.name"
                :value="item.id"
                :disabled="!item.enabled"
              />
            </el-select>
            <p v-if="!boundSkills.length" class="cap-empty">未绑定技能</p>
          </section>

          <section class="cap-group">
            <div class="group-title">
              <el-icon><Collection /></el-icon>
              <span>知识库</span>
            </div>
            <el-select
              v-model="editCaps.kbId"
              class="cap-select cap-select--kb"
              clearable
              placeholder="不绑定知识库"
            >
              <el-option
                v-for="item in datasets"
                :key="item.id"
                :label="item.name"
                :value="item.id"
                :disabled="!item.enabled"
              />
            </el-select>
            <p v-if="!editCaps.kbId" class="cap-empty">未绑定知识库</p>
          </section>

          <section class="cap-group">
            <div class="group-title">
              <el-icon><Cpu /></el-icon>
              <span>运行模型</span>
            </div>
            <el-select
              v-model="editCaps.modelId"
              class="cap-select cap-select--model"
              clearable
              placeholder="跟随平台默认"
            >
              <el-option
                v-for="item in modelOptions"
                :key="item.id"
                :label="modelLabel(item)"
                :value="item.id"
              />
            </el-select>
          </section>
        </aside>
      </div>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="promptFullscreen"
      title="系统提示词 · 全屏编辑"
      fullscreen
      append-to-body
      class="prompt-full-dialog"
    >
      <div class="prompt-full-body">
        <PromptEditor
          v-model="promptDraft"
          fullscreen
          :show-fullscreen="false"
          placeholder="描述智能体的角色、目标、行为边界与输出格式…"
        />
      </div>
      <template #footer>
        <el-button @click="promptFullscreen = false">取消</el-button>
        <el-button type="primary" @click="applyPromptFullscreen">应用并返回</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Box,
  ChatDotRound,
  Collection,
  Connection,
  CopyDocument,
  Cpu,
  DataAnalysis,
  EditPen,
  Loading,
  MagicStick,
  MoreFilled,
  Plus,
  Promotion,
  Reading,
  Refresh,
  Search,
  Tools,
  User
} from '@element-plus/icons-vue'
import {
  cloneAgent,
  deleteAgent,
  getAgent,
  getAgentCatalog,
  listAgents,
  updateAgent,
  type AgentCatalog,
  type AgentDeployment
} from '@/api/agents'
import { listPresets } from '@/api/presets'
import { listMcpServers, listMcpServerTools } from '@/api/mcp'
import { listModels } from '@/api/models'
import type { McpServer, McpTool, ModelConfig, Preset } from '@/types'
import PromptEditor from '@/components/PromptEditor.vue'

const router = useRouter()

const agents = ref<AgentDeployment[]>([])
const loading = ref(false)
const keyword = ref('')
const filter = ref<'all' | 'enabled' | 'disabled'>('all')

const filters = [
  { key: 'all' as const, label: '全部' },
  { key: 'enabled' as const, label: '已发布' },
  { key: 'disabled' as const, label: '已停用' }
]

const publishedCount = computed(() => agents.value.filter((item) => item.enabled).length)
const totalCalls = computed(() => agents.value.reduce((sum, item) => sum + item.call_count, 0))
const totalMessages = computed(() =>
  agents.value.reduce((sum, item) => sum + item.message_count, 0)
)

const filteredAgents = computed(() => {
  const text = keyword.value.trim().toLowerCase()
  return agents.value.filter((agent) => {
    if (filter.value === 'enabled' && !agent.enabled) return false
    if (filter.value === 'disabled' && agent.enabled) return false
    if (!text) return true
    return (
      agent.name.toLowerCase().includes(text) ||
      agent.agent_id.toLowerCase().includes(text) ||
      (agent.description || '').toLowerCase().includes(text)
    )
  })
})

function countOf(key: 'all' | 'enabled' | 'disabled') {
  if (key === 'enabled') return publishedCount.value
  if (key === 'disabled') return agents.value.length - publishedCount.value
  return agents.value.length
}

async function load() {
  loading.value = true
  try {
    const res = await listAgents()
    agents.value = res.data
  } finally {
    loading.value = false
  }
}

function goCreate() {
  router.push('/agents/create')
}

function goPublish(agent: AgentDeployment) {
  router.push(`/agents/${agent.agent_id}/publish`)
}

function experience(agent: AgentDeployment) {
  router.push(`/agents/${agent.agent_id}/experience`)
}

/* ---------------- 编辑 ---------------- */
interface BoundMcp {
  id: string
  name: string
  url: string
  enabled: boolean
  tools: McpTool[]
  toolsLoading: boolean
  toolsError: string | null
}

const editVisible = ref(false)
const saving = ref(false)
const editForm = reactive({
  agentId: '',
  name: '',
  description: '',
  system_prompt: '',
  access_mode: 'workspace' as 'readonly' | 'workspace' | 'full',
  web_search: false
})

const accessModeHint = computed(
  () =>
    ({
      readonly: '仅允许查询类工具；联网、写入与终端命令都会被系统拦截。',
      workspace:
        '允许文件读写与常规查询；联网命令、删除与终端等高风险操作会被拦截。',
      full: '允许所有已启用工具，包括联网请求与终端命令；仅建议用于可信智能体。'
    })[editForm.access_mode] || ''
)
// 系统提示词全屏编辑：独立草稿，点「应用并返回」才回写到编辑表单
const promptFullscreen = ref(false)
const promptDraft = ref('')

function openPromptFullscreen() {
  promptDraft.value = editForm.system_prompt || ''
  promptFullscreen.value = true
}

function applyPromptFullscreen() {
  editForm.system_prompt = promptDraft.value
  promptFullscreen.value = false
}

const mcpServers = ref<McpServer[]>([])
const catalogPlugins = ref<AgentCatalog['plugins']>([])
const catalogSkills = ref<AgentCatalog['skills']>([])
const datasets = ref<AgentCatalog['datasets']>([])
const modelOptions = ref<ModelConfig[]>([])

/** 编辑中的能力绑定，保存时写回底层预设 */
const editCaps = reactive({
  mcpIds: [] as string[],
  pluginIds: [] as string[],
  skillIds: [] as string[],
  kbId: null as string | null,
  modelId: ''
})

const boundMcps = ref<BoundMcp[]>([])
const boundPlugins = computed(() =>
  catalogPlugins.value.filter((item) => editCaps.pluginIds.includes(item.id))
)
const boundSkills = computed(() =>
  catalogSkills.value.filter((item) => editCaps.skillIds.includes(item.id))
)
const boundKbName = computed(
  () => datasets.value.find((item) => item.id === editCaps.kbId)?.name || ''
)
const boundToolCount = computed(() =>
  boundMcps.value.reduce((sum, item) => sum + item.tools.length, 0)
)

function modelLabel(item: ModelConfig) {
  return `${item.name}${item.model && item.model !== item.name ? ` · ${item.model}` : ''}`
}

async function openEdit(agent: AgentDeployment) {
  try {
    const [detail, presets, catalogRes, modelsRes, serversRes] = await Promise.all([
      getAgent(agent.agent_id),
      listPresets(),
      getAgentCatalog(),
      listModels(),
      listMcpServers()
    ])
    const preset = presets.data.find((item) => item.id === detail.data.preset_id)
    editForm.agentId = agent.agent_id
    editForm.name = detail.data.name
    editForm.description = detail.data.description
    editForm.system_prompt = preset?.system_prompt || ''
    editForm.access_mode =
      (detail.data.access_mode as 'readonly' | 'workspace' | 'full') || 'workspace'
    editForm.web_search = Boolean(detail.data.web_search)
    fillCapabilities(preset, catalogRes.data, modelsRes.data, serversRes.data)
    editVisible.value = true
  } catch {
    ElMessage.error('读取智能体配置失败')
  }
}

/** 将预设绑定的能力填充到编辑控件；ids 为 null 表示继承全部已启用项 */
function fillCapabilities(
  preset: Preset | undefined,
  catalog: AgentCatalog,
  models: ModelConfig[],
  servers: McpServer[]
) {
  mcpServers.value = servers
  catalogPlugins.value = catalog.plugins
  catalogSkills.value = catalog.skills
  datasets.value = [...catalog.datasets]
  modelOptions.value = [...models]

  editCaps.mcpIds =
    preset?.mcp_server_ids ?? servers.filter((item) => item.enabled).map((item) => item.id)
  editCaps.pluginIds =
    preset?.plugin_ids ?? catalog.plugins.filter((item) => item.enabled).map((item) => item.id)
  editCaps.skillIds = preset?.skill_ids || []
  editCaps.kbId = preset?.kb_dataset_id || null
  editCaps.modelId = preset?.model_config_id || ''

  // 历史知识库 / 模型可能已从目录中移除，补一个占位选项保证能正确回显
  if (editCaps.kbId && !datasets.value.some((item) => item.id === editCaps.kbId)) {
    datasets.value.push({
      id: editCaps.kbId,
      name: preset?.kb_dataset_name || editCaps.kbId,
      enabled: true
    })
  }
  if (editCaps.modelId && !modelOptions.value.some((item) => item.id === editCaps.modelId)) {
    modelOptions.value.push({
      id: editCaps.modelId,
      name: '已下线模型',
      provider: '',
      model: editCaps.modelId,
      base_url: null,
      api_key: null,
      reasoning_effort: null,
      max_tokens: null,
      is_active: false
    })
  }

  syncBoundMcps()
}

/** 按当前选中的 MCP 刷新卡片，并异步探测各自工具 */
function syncBoundMcps() {
  const map = new Map(mcpServers.value.map((item) => [item.id, item]))
  boundMcps.value = editCaps.mcpIds
    .map((id) => map.get(id))
    .filter((item): item is McpServer => Boolean(item))
    .map((item) => ({
      id: item.id,
      name: item.name,
      url: item.url || '',
      enabled: item.enabled,
      tools: [],
      toolsLoading: false,
      toolsError: null
    }))
  boundMcps.value.forEach((item) => void loadMcpTools(item))
}

async function loadMcpTools(item: BoundMcp) {
  item.toolsLoading = true
  item.toolsError = null
  try {
    const res = await listMcpServerTools(item.id, true)
    item.tools = res.data.tools || []
    item.toolsError = res.data.error || null
  } catch {
    item.toolsError = '连接失败或超时'
  } finally {
    item.toolsLoading = false
  }
}

async function saveEdit() {
  if (!editForm.agentId) return
  if (!editForm.name.trim()) {
    ElMessage.warning('名称不能为空')
    return
  }
  saving.value = true
  try {
    await updateAgent(editForm.agentId, {
      name: editForm.name.trim(),
      description: editForm.description,
      system_prompt: editForm.system_prompt,
      mcp_server_ids: editCaps.mcpIds,
      plugin_ids: editCaps.pluginIds,
      skill_ids: editCaps.skillIds,
      kb_dataset_id: editCaps.kbId,
      kb_dataset_name: boundKbName.value || null,
      model_config_id: editCaps.modelId || null,
      access_mode: editForm.access_mode,
      web_search: editForm.web_search
    })
    ElMessage.success('已保存')
    editVisible.value = false
    await load()
  } finally {
    saving.value = false
  }
}

/* ---------------- 更多操作 ---------------- */
async function onCommand(command: string, agent: AgentDeployment) {
  if (command === 'clone') {
    try {
      const res = await cloneAgent(agent.agent_id)
      ElMessage.success(`已创建「${res.data.name}」，可直接修改配置`)
      await load()
      await openEdit(res.data)
    } catch {
      ElMessage.error('克隆失败，请重试')
    }
    return
  }
  if (command === 'toggle') {
    try {
      const res = await updateAgent(agent.agent_id, { enabled: !agent.enabled })
      ElMessage.success(res.data.enabled ? '已启用对外调用' : '已停用对外调用')
      await load()
    } catch {
      ElMessage.error('操作失败，请重试')
    }
    return
  }
  if (command === 'delete') {
    try {
      await ElMessageBox.confirm(
        '吊销后外部调用与网页嵌入立即失效，底层 Agent 预设仍保留。确定吊销？',
        '吊销发布',
        { type: 'warning', confirmButtonText: '吊销', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
    try {
      await deleteAgent(agent.agent_id)
      ElMessage.success('已吊销发布')
      await load()
    } catch {
      ElMessage.error('吊销失败，请重试')
    }
  }
}

/* ---------------- 展示辅助 ---------------- */
function modeLabel(mode: string) {
  return (
    {
      aiops: '运维模式',
      coding: '编程模式',
      creator: '创造模式',
      plugin: '插件模式',
      standard: '标准模式'
    }[mode] || '标准模式'
  )
}

function fmtDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(
    date.getDate()
  ).padStart(2, '0')}`
}

function fmtTime(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return `${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(
    2,
    '0'
  )} ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

onMounted(load)
</script>

<style scoped lang="scss">
.agent-list-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  width: 100%;
  max-width: none;
  margin: 0;
}

/* ------------------------------------------------ 页头 */
.list-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px;
  padding: 22px 24px;
  background:
    radial-gradient(720px 200px at 0% 0%, rgb(59 130 246 / 10%), transparent 70%),
    var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 16px;
  box-shadow: var(--app-shadow-sm);
}

.head-text {
  min-width: 0;

  h2 {
    margin: 8px 0 4px;
    font-size: 22px;
    font-weight: 800;
    color: var(--app-text-1);
    letter-spacing: -0.3px;
  }

  p {
    margin: 0;
    font-size: 12.5px;
    color: var(--app-text-3);
  }
}

.head-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 600;
  color: #2563eb;
  background: rgb(59 130 246 / 10%);
  border: 1px solid rgb(59 130 246 / 20%);
  border-radius: 999px;
}

.create-btn {
  flex-shrink: 0;
  height: 40px;
  background: linear-gradient(135deg, #2563eb, #6d5efc);
  border: none;
  border-radius: 10px;
  box-shadow: 0 8px 20px rgb(59 130 246 / 26%);
}

/* ------------------------------------------------ 概览 */
.summary-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.summary-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 13px;
  box-shadow: var(--app-shadow-sm);

  small {
    display: block;
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  strong {
    display: block;
    margin-top: 2px;
    font-size: 20px;
    font-weight: 800;
    color: var(--app-text-1);
    font-variant-numeric: tabular-nums;
  }
}

.summary-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  font-size: 17px;
  color: #2563eb;
  background: rgb(59 130 246 / 10%);
  border-radius: 10px;

  &--green {
    color: #059669;
    background: rgb(5 150 105 / 10%);
  }

  &--amber {
    color: #d97706;
    background: rgb(217 119 6 / 10%);
  }

  &--violet {
    color: #7c3aed;
    background: rgb(124 58 237 / 10%);
  }
}

/* ------------------------------------------------ 工具栏 */
.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 12px;
}

.search {
  width: 300px;
}

.seg {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 9px;
}

.seg-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 7px;
  transition: all 0.16s;

  &.active {
    font-weight: 600;
    color: #2563eb;
    background: var(--app-surface);
    box-shadow: 0 1px 4px rgb(15 23 42 / 10%);
  }
}

.seg-count {
  font-size: 10.5px;
  color: var(--app-text-3);
  font-variant-numeric: tabular-nums;
}

.refresh {
  margin-left: auto;
}

/* ------------------------------------------------ 卡片 */
.agent-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 14px;
  min-height: 120px;
}

.agent-card {
  display: flex;
  flex-direction: column;
  padding: 16px 18px 14px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 14px;
  box-shadow: var(--app-shadow-sm);
  transition: border-color 0.18s, box-shadow 0.18s, transform 0.18s;

  &:hover {
    border-color: rgb(59 130 246 / 40%);
    box-shadow: 0 12px 28px rgb(15 23 42 / 9%);
    transform: translateY(-2px);
  }

  &.disabled {
    opacity: 0.68;
  }
}

.card-head {
  display: flex;
  align-items: center;
  gap: 11px;
}

.agent-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  overflow: hidden;
  font-size: 21px;
  background: linear-gradient(135deg, rgb(59 130 246 / 15%), rgb(109 94 252 / 15%));
  border: 1px solid rgb(59 130 246 / 18%);
  border-radius: 12px;

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
}

.card-title {
  flex: 1;
  min-width: 0;

  strong {
    display: block;
    overflow: hidden;
    font-size: 14px;
    font-weight: 700;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    display: block;
    margin-top: 2px;
    font-family: 'JetBrains Mono', Consolas, monospace;
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.status {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  font-size: 10.5px;
  font-weight: 600;
  border-radius: 999px;

  i {
    width: 5px;
    height: 5px;
    border-radius: 50%;
  }

  &.on {
    color: #047857;
    background: rgb(5 150 105 / 10%);

    i {
      background: #10b981;
    }
  }

  &.off {
    color: var(--app-text-3);
    background: var(--app-surface-soft);

    i {
      background: #94a3b8;
    }
  }
}

.card-desc {
  display: -webkit-box;
  min-height: 38px;
  margin: 12px 0 10px;
  overflow: hidden;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--app-text-2);
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.card-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 12px;
}

.tag {
  padding: 2px 8px;
  font-size: 10.5px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: 5px;

  &--mode {
    color: #2563eb;
    background: rgb(59 130 246 / 8%);
  }

  &--creator {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    color: #7c3aed;
    background: rgb(124 58 237 / 8%);
  }
}

.card-metrics {
  display: flex;
  align-items: flex-end;
  gap: 18px;
  padding: 10px 0;
  margin-top: auto;
  border-top: 1px dashed var(--app-border);

  strong {
    display: inline-block;
    margin-right: 3px;
    font-size: 15px;
    font-weight: 700;
    color: var(--app-text-1);
    font-variant-numeric: tabular-nums;
  }

  small {
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.metrics-right {
  margin-left: auto;
  text-align: right;
}

.card-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  padding-top: 10px;
  border-top: 1px solid var(--app-border);

  .el-button + .el-button {
    margin-left: 0;
  }
}

.more-btn {
  margin-left: auto !important;
}

/* ------------------------------------------------ 编辑弹窗 · 能力绑定 */
.edit-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 24px;
  height: min(72vh, 700px);
  min-height: 440px;
}

.edit-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding-right: 2px;
  overflow-y: auto;

  :deep(.el-form) {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 0;
  }

  :deep(.el-form-item) {
    margin-bottom: 16px;
  }
}

.prompt-form-item {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  margin-bottom: 0;

  :deep(.el-form-item__content) {
    display: flex;
    flex: 1;
    align-items: stretch;
    min-height: 0;
  }
}

.prompt-label {
  display: flex;
  align-items: baseline;
  gap: 10px;
  width: 100%;
}

.prompt-tip {
  font-size: 12px;
  font-weight: 400;
  color: var(--app-text-3);
}

.access-tip {
  margin: 6px 0 0;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.prompt-full-body {
  display: flex;
  height: calc(100vh - 168px);
  min-height: 320px;
}

.cap-panel {
  min-width: 0;
  min-height: 0;
  padding: 16px;
  overflow-y: auto;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 14px;
}

.cap-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 12px;

  h4 {
    margin: 0;
    font-size: 13.5px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  p {
    margin: 3px 0 0;
    font-size: 11px;
    line-height: 1.5;
    color: var(--app-text-3);
  }
}

.cap-head-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  font-size: 17px;
  color: #2563eb;
  background: rgb(59 130 246 / 12%);
  border-radius: 10px;
}

.cap-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
  margin-bottom: 14px;

  span {
    padding: 7px 4px;
    font-size: 10.5px;
    color: var(--app-text-3);
    text-align: center;
    background: var(--app-surface);
    border: 1px solid var(--app-border);
    border-radius: 8px;
  }

  strong {
    display: block;
    margin-bottom: 1px;
    font-size: 15px;
    font-weight: 800;
    color: var(--app-text-1);
    font-variant-numeric: tabular-nums;
  }
}

.cap-group + .cap-group {
  margin-top: 14px;
}

.group-title {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 7px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--app-text-2);

  .el-icon {
    font-size: 13px;
    color: #2563eb;
  }

  small {
    margin-left: auto;
    font-size: 10px;
    font-weight: 500;
    color: var(--app-text-3);
  }
}

.mcp-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.mcp-card {
  padding: 10px 11px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.mcp-card-head {
  display: flex;
  align-items: center;
  gap: 8px;

  strong {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    font-size: 12px;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.mcp-state {
  flex-shrink: 0;
  padding: 2px 6px;
  font-size: 9.5px;
  font-weight: 600;
  border-radius: 999px;

  &.on {
    color: #047857;
    background: rgb(5 150 105 / 10%);
  }

  &.off {
    color: var(--app-text-3);
    background: var(--app-surface-soft);
  }
}

.mcp-url {
  margin-top: 3px;
  overflow: hidden;
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 10px;
  color: var(--app-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tool-area {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  max-height: 120px;
  margin-top: 8px;
  overflow: auto;
}

.tool-chip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 10px;
  color: #2563eb;
  background: rgb(59 130 246 / 8%);
  border: 1px solid rgb(59 130 246 / 18%);
  border-radius: 6px;
}

.tool-hint {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 10.5px;
  color: var(--app-text-3);

  &--error {
    color: #b45309;
  }
}

.cap-select {
  width: 100%;
  margin-bottom: 8px;

  :deep(.el-select__wrapper) {
    min-height: 32px;
    font-size: 12px;
    border-radius: 8px;
  }

  :deep(.el-tag) {
    font-size: 11px;
  }
}

.opt-name {
  float: left;
}

.opt-sub {
  float: right;
  margin-left: 14px;
  font-size: 10.5px;
  color: var(--app-text-3);
}

.cap-empty {
  padding: 8px 10px;
  margin: 0;
  font-size: 10.5px;
  color: var(--app-text-3);
  background: var(--app-surface);
  border: 1px dashed var(--app-border);
  border-radius: 8px;
}

.spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 1080px) {
  .summary-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .toolbar {
    flex-wrap: wrap;

    .search {
      width: 100%;
    }

    .refresh {
      margin-left: 0;
    }
  }
}

@media (max-width: 860px) {
  .edit-layout {
    grid-template-columns: 1fr;
    height: auto;
    min-height: 0;
  }

  .edit-main {
    overflow: visible;
  }

  .prompt-form-item {
    flex: none;
  }

  .prompt-form-item :deep(.prompt-editor) {
    min-height: 300px;
  }

  .cap-panel {
    overflow: visible;
  }
}
</style>
