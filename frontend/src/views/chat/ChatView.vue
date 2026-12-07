<template>
  <div class="chat-view">
    <!-- 右侧聊天主区 -->
    <div class="chat-main">
      <!-- 顶部：会话标题 + 模式 / Preset / 模型配置（切换后立即同步到会话） -->
      <div class="chat-header">
        <div class="chat-header-left">
          <div class="chat-header-icon">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
              <path d="M12 2v3M8 5h8a4 4 0 0 1 4 4v6a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4Z" />
              <circle cx="9" cy="11" r="1.1" fill="currentColor" stroke="none" />
              <circle cx="15" cy="11" r="1.1" fill="currentColor" stroke="none" />
              <path d="M9 15h6" />
            </svg>
          </div>
          <div class="chat-header-text">
            <span class="chat-title">{{ currentSession?.title || '智能助手' }}</span>
            <span class="chat-subtitle">智能助手 · 支持工具调用与多轮对话</span>
          </div>
          <button
            type="button"
            class="memory-badge"
            :class="{ active: memoryBadgeCount > 0 }"
            data-testid="memory-badge"
            :title="`查看本次对话注入的 ${memoryBadgeCount} 条记忆`"
            @click="memoryDrawer = true"
          >
            <span class="memory-badge-icon">🧠</span>
            <span class="memory-badge-text">记忆已应用 {{ memoryBadgeCount }} 条</span>
          </button>
        </div>

        <div class="chat-header-right">
          <span v-if="teamHint" class="team-hint" :title="teamHintTitle">
            <el-icon><Share /></el-icon>{{ teamHint }}
          </span>
          <div class="header-tools">
            <WorkspacePicker :session="currentSession ?? null" @changed="onWorkspaceChanged" />
            <span class="header-divider" />
            <el-select
              v-model="selectedPresetId"
              placeholder="选择预设"
              clearable
              size="small"
              class="header-select preset-select"
              style="width: 142px"
              placement="bottom-end"
              popper-class="chat-header-popper"
              :title="currentPreset?.description || currentPreset?.name || '选择预设'"
              @change="applyConfigToSession"
            >
              <template #prefix>
                <el-icon class="header-select-icon"><MagicStick /></el-icon>
              </template>
              <el-option v-for="p in filteredPresets" :key="p.id" :label="p.name" :value="p.id" />
            </el-select>
            <el-select
              v-model="selectedModelConfigId"
              placeholder="选择模型"
              clearable
              size="small"
              class="header-select model-select"
              style="width: 190px"
              placement="bottom-end"
              popper-class="chat-header-popper"
              :title="modelSelectorTitle"
              @change="applyConfigToSession"
            >
              <template #prefix>
                <el-icon class="header-select-icon"><Cpu /></el-icon>
              </template>
              <el-option value="__auto__" label="Auto">
                <div class="header-opt">
                  <span class="header-opt-name" style="font-weight:600">⚡ Auto（智能调度）</span>
                  <span class="header-opt-meta">
                    <span
                      v-if="lastAutoChoiceTag"
                      :class="['auto-tag', `auto-tag--${lastAutoChoiceTag}`]"
                    >{{ ({ fast: '快', strong: '强', visual: '视', default: '默' } as any)[lastAutoChoiceTag] || lastAutoChoiceTag }}</span>
                    {{ lastAutoChoice || '根据内容自动选模型' }}
                    <span v-if="lastAutoReason" class="auto-reason">· {{ lastAutoReason }}</span>
                  </span>
                </div>
              </el-option>
              <el-option
                v-for="m in models"
                :key="m.id"
                :label="m.name"
                :value="m.id"
              >
                <div class="header-opt">
                  <span class="header-opt-name">{{ m.name }}</span>
                  <span class="header-opt-meta">{{ m.provider }} · {{ m.model }}</span>
                </div>
              </el-option>
            </el-select>
          </div>
        </div>
      </div>

      <!-- 多 Agent 协作实时面板（仅在团队运行/最近一次团队存在时显示） -->
      <div v-if="teamState" class="team-panel-wrap">
        <TeamPanel
          :team="teamState"
          :collapsed="teamCollapsed"
          @toggle="teamCollapsed = !teamCollapsed"
          @open-board="openTeamBoard"
        />
      </div>

      <!-- 消息流 -->
      <MessageList
        :messages="messages"
        :session-id="currentSessionId"
        :coding-mode="isCodingMode"
        :show-web-sources="showWebSources"
        @ask="openAsk"
        @mode-suggestion="onModeSuggestion"
      />

      <!-- 助手提问：交互式弹窗，回答后运行继续 -->
      <AskDialog :ask="activeAsk" @done="onAskDone" />

      <!-- 排队中的消息：当前回复未结束时发送的消息进入队列，结束后自动依次发送 -->
      <div v-if="currentQueue.length" class="queue-strip">
        <span class="queue-label">排队中（{{ currentQueue.length }}）</span>
        <span v-for="q in currentQueue" :key="q.id" class="queue-item">
          <span class="queue-text">{{ q.preview }}</span>
          <el-icon class="queue-remove" title="取消排队" @click="removeQueued(q.id)">
            <Close />
          </el-icon>
        </span>
        <span class="queue-tip">当前回复结束后将自动发送</span>
      </div>

      <!-- 推荐问题条：基于当前会话绑定知识库生成，点击填入输入框 -->
      <SuggestBar
        v-show="!sending"
        :session-id="currentSessionId"
        @select="onSuggestSelect"
      />

      <!-- 无感记忆提取提示：浮在输入框上方，不打断输入 -->
      <transition name="memory-toast">
        <div v-if="memoryToast" class="memory-toast" role="status">
          <span class="memory-toast-glow">✨</span>
          <span class="memory-toast-text">
            已自动记住：<strong>{{ memoryToast.content }}</strong>
          </span>
          <span class="memory-toast-chip">{{ memoryCategoryLabel(memoryToast.category) }}</span>
        </div>
      </transition>

      <!-- 底部输入区 -->
      <ChatInput
        ref="chatInputRef"
        :sending="sending"
        :queued="currentQueue.length"
        :team-enabled="teamEnabled"
        :team-trigger="teamTrigger"
        :agent-allowed="agentAllowed"
        :show-web-sources="showWebSources"
        @update:show-web-sources="showWebSources = $event"
        @send="handleSend"
        @cancel="handleCancel"
        @memory-created="onMemoryCreated"
      />

      <!-- 当前对话记忆抽屉：白盒展示本轮注入内容，可忽略或删除 -->
      <el-drawer
        v-model="memoryDrawer"
        class="memory-drawer"
        direction="rtl"
        size="380px"
        :with-header="false"
        append-to-body
      >
        <div class="memory-drawer-shell">
          <div class="memory-drawer-head">
            <span class="memory-drawer-orb">🧠</span>
            <div class="memory-drawer-title">
              <strong>本次对话记忆</strong>
              <small>
                已注入 {{ memoryBadgeCount }} 条
                <template v-if="memoryDebug">
                  · Token {{ memoryDebug.token_used || 0 }}/{{ memoryDebug.token_budget || 0 }}
                </template>
                · 仅对当前账号生效
              </small>
            </div>
            <button
              type="button"
              class="memory-drawer-close"
              aria-label="关闭记忆抽屉"
              @click="memoryDrawer = false"
            >
              <el-icon><Close /></el-icon>
            </button>
          </div>

          <div class="memory-drawer-body">
            <div v-if="!visibleMemories.length" class="memory-drawer-empty">
              <span class="memory-empty-orb">🧠</span>
              <strong>当前对话暂无注入记忆</strong>
              <p>发送包含「记住」「以后」「我负责」等内容的句子，或点击输入框的 🧠+ 手动添加。</p>
            </div>
            <transition-group
              v-else
              name="memory-row"
              tag="div"
              class="memory-drawer-list"
            >
              <article
                v-for="item in visibleMemories"
                :key="item.id"
                class="memory-drawer-item"
                :class="`cat-${item.category}`"
              >
                <div class="memory-item-top">
                  <span class="memory-cat">{{ memoryCategoryLabel(item.category) }}</span>
                  <span class="memory-source">
                    {{ item.source === 'auto' ? '自动记录' : '手动添加' }}
                  </span>
                  <span v-if="item.score" class="memory-score">
                    相关度 {{ Math.round(Number(item.score) * 100) }}%
                  </span>
                </div>
                <p class="memory-content">{{ item.content }}</p>
                <div class="memory-item-actions">
                  <button type="button" title="本次对话忽略" @click="ignoreMemory(item)">
                    <el-icon><Hide /></el-icon>
                    忽略
                  </button>
                  <button
                    type="button"
                    class="danger"
                    title="从记忆库删除"
                    @click="deleteMemory(item)"
                  >
                    <el-icon><Delete /></el-icon>
                    删除
                  </button>
                </div>
              </article>
            </transition-group>
          </div>

          <div class="memory-drawer-foot">
            <span>💡 记忆只在相关话题中注入</span>
            <button type="button" class="memory-center-link" @click="openMemoryCenter">
              打开记忆中心
              <el-icon><ArrowRight /></el-icon>
            </button>
          </div>
        </div>
      </el-drawer>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowRight, Close, Cpu, Delete, Hide, MagicStick, Share } from '@element-plus/icons-vue'
import MessageList, { type DisplayMessage } from './components/MessageList.vue'
import TeamPanel from './components/TeamPanel.vue'
import ChatInput from './components/ChatInput.vue'
import SuggestBar from './components/SuggestBar.vue'
import WorkspacePicker from './components/WorkspacePicker.vue'
import AskDialog from './components/AskDialog.vue'
import { cancelRun, createRun, getActiveRun, listMessages, runStreamUrl, updateSession } from '@/api/chat'
import { getAgentTeamConfig, getLatestAgentTeam } from '@/api/agentTeams'
import {
  deleteMemoryItem,
  listMemoryItems,
  type MemoryCategory,
  type MemoryItem
} from '@/api/memory'
import { listModels } from '@/api/models'
import { listPresets } from '@/api/presets'
import { fetchMe } from '@/api/auth'
import { useChatStore } from '@/store/chat'
import type { QueuedPayload } from '@/store/chat'
import type {
  AgentTeamState,
  AskPayload,
  ContentBlock,
  ModelConfig,
  Preset,
  StreamEvent
} from '@/types'

const route = useRoute()
const router = useRouter()
const chat = useChatStore()// 会话列表放在左侧栏，这里共用同一份状态；排队队列也放 store，切页后不丢失
const { sessions, currentSessionId, sendQueue } = storeToRefs(chat)
const messages = ref<DisplayMessage[]>([])
const sending = ref(false)
const activeRunId = ref<string | null>(null)
const models = ref<ModelConfig[]>([])
const presets = ref<Preset[]>([])
// Auto 模式最近一次调度结果（run/start 事件回传）
const lastAutoChoice = ref<string>('')        // 展示名：如 "qwen3-8-27b"
const lastAutoReason = ref<string>('')        // 调度原因：如 "命中 2 个复杂关键词"
const lastAutoChoiceTag = ref<'visual' | 'strong' | 'fast' | 'default' | ''>('')

// ---- 多 Agent 协作状态 ----
const teamState = ref<AgentTeamState | null>(null)
const teamCollapsed = ref(localStorage.getItem('chat.team_collapsed') === '1')
// 对话中是否展示「联网搜索来源」卡片（默认展示，按设备记忆）
const showWebSources = ref(localStorage.getItem('chat.show_web_sources') !== '0')
const teamEnabled = ref(false)
// 当前账号是否拥有 Agent 模式权限（chat.agent），默认可用，拉到 /auth/me 后校正
const agentAllowed = ref(true)
const teamTrigger = ref<'command' | 'always'>('command')

// ---- 记忆白盒化：本轮注入内容 / 无感提取提示 / 手动添加 ----
const memoryDrawer = ref(false)
const injectedMemories = ref<MemoryItem[]>([])
// 本轮记忆检索调试数据（Token/召回/未注入原因），来自 run/start SSE
const memoryDebug = ref<{
  token_used?: number
  token_budget?: number
  max_recall?: number
  latency_ms?: number
} | null>(null)
const ignoredMemoryIds = ref<string[]>([])
const memoryToast = ref<{ content: string; category: MemoryCategory } | null>(null)
const memoryToastQueue = ref<{ content: string; category: MemoryCategory }[]>([])
const visibleMemories = computed(() =>
  injectedMemories.value.filter((item) => !ignoredMemoryIds.value.includes(item.id))
)
const memoryBadgeCount = computed(() => visibleMemories.value.length)
const MEMORY_CATEGORY_LABEL: Record<MemoryCategory, string> = {
  preference: '偏好',
  fact: '事实',
  instruction: '指令'
}
let memoryCache: MemoryItem[] = []
let memoryCacheReady = false
let memoryBaseline = new Set<string>()
let memoryToastTimer: number | undefined
let memoryToastSwapTimer: number | undefined

function memoryCategoryLabel(category: MemoryCategory) {
  return MEMORY_CATEGORY_LABEL[category] || '记忆'
}

async function loadMemoryCache() {
  try {
    const res = await listMemoryItems()
    memoryCache = res.data || []
    memoryCacheReady = true
  } catch {
    memoryCacheReady = false
  }
}

/** run/start 后对比基线，找出本轮被后台自动提取的新记忆 */
async function detectCapturedMemories() {
  const baseline = memoryBaseline
  const wasReady = memoryCacheReady
  try {
    const res = await listMemoryItems()
    const items = res.data || []
    memoryCache = items
    memoryCacheReady = true
    if (!wasReady) return
    const sessionId = currentSessionId.value
    const fresh = items.filter(
      (item) =>
        !baseline.has(item.id) &&
        item.source === 'auto' &&
        (!item.session_id || item.session_id === sessionId)
    )
    if (fresh.length) queueMemoryToasts(fresh)
  } catch {
    /* 记忆是增强能力，失败不打断对话 */
  }
}

function queueMemoryToasts(items: MemoryItem[]) {
  items.forEach((item) =>
    memoryToastQueue.value.push({ content: item.content, category: item.category })
  )
  if (!memoryToast.value) showNextMemoryToast()
}

function showNextMemoryToast() {
  if (memoryToast.value || !memoryToastQueue.value.length) return
  memoryToast.value = memoryToastQueue.value.shift()!
  window.clearTimeout(memoryToastTimer)
  memoryToastTimer = window.setTimeout(() => {
    memoryToast.value = null
    // 等淡出动画结束再展示下一条
    memoryToastSwapTimer = window.setTimeout(showNextMemoryToast, 280)
  }, 3000)
}

function ignoreMemory(item: MemoryItem) {
  if (!ignoredMemoryIds.value.includes(item.id)) {
    ignoredMemoryIds.value = [...ignoredMemoryIds.value, item.id]
  }
  ElMessage.success({ message: '本次对话已忽略该记忆', duration: 1400 })
}

function openMemoryCenter() {
  memoryDrawer.value = false
  router.push('/memory-center')
}

async function deleteMemory(item: MemoryItem) {
  try {
    await deleteMemoryItem(item.id)
    injectedMemories.value = injectedMemories.value.filter((row) => row.id !== item.id)
    memoryCache = memoryCache.filter((row) => row.id !== item.id)
    ElMessage.success('记忆已删除')
  } catch {
    ElMessage.error('删除失败，请稍后重试')
  }
}

function onMemoryCreated(item: MemoryItem) {
  memoryCache = [item, ...memoryCache.filter((row) => row.id !== item.id)]
  memoryCacheReady = true
  // 手动添加后立即展示在角标/抽屉中，形成“已记住”的即时反馈
  if (!injectedMemories.value.some((row) => row.id === item.id)) {
    injectedMemories.value = [item, ...injectedMemories.value]
  }
  ignoredMemoryIds.value = ignoredMemoryIds.value.filter((id) => id !== item.id)
}
// 团队面板「在团队协作中查看」：跳转看板并定位到当前团队
function openTeamBoard(teamId: string) {
  if (!teamId) return
  router.push({ path: '/agent-teams', query: { team: teamId } })
}

const teamHint = computed(() => {
  if (!teamEnabled.value) return ''
  return teamTrigger.value === 'always' ? '团队协作中' : '/team 团队协作'
})
const teamHintTitle = computed(() =>
  teamTrigger.value === 'always'
    ? '多 Agent 协作已开启：每条消息都会拆解任务、由成员分工执行'
    : '多 Agent 协作已开启：发送 /team + 目标，由队长拆解任务、成员分工执行'
)

watch(teamCollapsed, (value) => {
  localStorage.setItem('chat.team_collapsed', value ? '1' : '0')
})

watch(showWebSources, (value) => {
  localStorage.setItem('chat.show_web_sources', value ? '1' : '0')
})

// 提问弹窗：activeAskBlock 指向消息中的 ask 块，回答后置空关闭弹窗
const activeAskBlock = ref<ContentBlock | null>(null)
const activeAsk = computed<AskPayload | null>(() => {
  const b = activeAskBlock.value
  if (!b || b.status !== 'pending') return null
  return {
    askId: String(b.askId ?? ''),
    title: String(b.title ?? ''),
    question: String(b.question ?? ''),
    placeholder: String(b.placeholder ?? ''),
    suggestions: Array.isArray(b.suggestions) ? (b.suggestions as string[]) : []
  }
})

function openAsk(block: ContentBlock) {
  if (block.status && block.status !== 'pending') return
  activeAskBlock.value = block
}

function onAskDone(_askId: string, answer: string) {
  const block = activeAskBlock.value
  if (block) {
    block.status = answer ? 'answered' : 'skipped'
    block.answer = answer
  }
  activeAskBlock.value = null
}

// 模式过滤：只展示当前模式下的 Preset
const chatMode = ref<Preset['mode']>(
  (localStorage.getItem('chat.mode') as Preset['mode']) || 'standard'
)
// 工坊/智能体生成的预设在对话下拉框中隐藏，只保留平台默认与手动创建的预设
const filteredPresets = computed(() =>
  presets.value.filter((item) => item.origin !== 'studio')
)
const currentPreset = computed(
  () => presets.value.find((x) => x.id === selectedPresetId.value) ?? null
)
/** 编程模式：代码块展示「运行」按钮，可真实执行代码 */
const isCodingMode = computed(() => currentPreset.value?.mode === 'coding')
const currentModel = computed(
  () => models.value.find((x) => x.id === selectedModelConfigId.value) ?? null
)
const modelSelectorTitle = computed(() => {
  if (selectedModelConfigId.value === '__auto__') {
    const tagMap: Record<string, string> = { fast: '快模型', strong: '强推理', visual: '视觉', default: '默认' }
    const tag = lastAutoChoiceTag.value ? ` [${tagMap[lastAutoChoiceTag.value] || lastAutoChoiceTag.value}]` : ''
    const reason = lastAutoReason.value ? `\n原因：${lastAutoReason.value}` : ''
    return `⚡ Auto（智能调度）${tag}\n${lastAutoChoice.value || '根据内容自动选模型'}${reason}`
  }
  return currentModel.value ? `${currentModel.value.provider} · ${currentModel.value.model}` : '选择模型'
})
const currentSession = computed(() => sessions.value.find((x) => x.id === currentSessionId.value))
// 全局默认预设（后端激活项，通常是「标准模式」）：新会话固定使用，不继承上次选择
const defaultPresetId = computed(
  () => filteredPresets.value.find((x) => x.is_active)?.id ?? filteredPresets.value[0]?.id ?? null
)

// 顶部两个选择：直接作用于当前会话（字符串 ID，切勿用 Number 转换）
// 默认 Auto 智能调度（__auto__），回退到模型激活项或首项
const selectedModelConfigId = ref<string | null>(localStorage.getItem('chat.model_config_id') || '__auto__')
const selectedPresetId = ref<string | null>(localStorage.getItem('chat.preset_id') || null)

let eventSource: EventSource | null = null
let currentRunId = ''
// 记住最后打开的会话，刷新/切页回来后恢复到同一会话
const LAST_SESSION_KEY = 'chat.session_id'

onMounted(async () => {
  void loadAgentPermission()
  void loadMemoryCache()
  await Promise.all([refreshSessions(), loadConfigs()])
  // 优先打开「会话历史」页指定的会话，其次恢复上次打开的会话
  const wanted = typeof route.query.session === 'string' ? route.query.session : ''
  const stored = localStorage.getItem(LAST_SESSION_KEY)
  const target =
    sessions.value.find((s) => s.id === wanted) ??
    sessions.value.find((s) => s.id === stored) ??
    sessions.value[0]
  if (target) {
    await selectSession(target.id)
  }
})

// 已停留在对话页时，从会话历史再次跳转也能切换
watch(
  () => route.query.session,
  (id) => {
    if (typeof id !== 'string' || !id || id === currentSessionId.value) return
    if (sessions.value.some((s) => s.id === id)) selectSession(id)
  }
)

// 当前会话被删除（左侧会话菜单的操作）时，自动切到剩余会话
watch(sessions, (list) => {
  if (!currentSessionId.value) return
  if (list.some((s) => s.id === currentSessionId.value)) return
  currentSessionId.value = ''
  messages.value = []
  if (list.length) {
    void selectSession(list[0]!.id)
    router.replace({ path: '/chat', query: { session: list[0]!.id } })
  } else {
    router.replace({ path: '/chat' })
  }
})

// 从设置页返回/窗口重新聚焦时刷新多 Agent 开关提示
function onWindowFocus() {
  void refreshTeamConfig()
}

onMounted(() => {
  window.addEventListener('focus', onWindowFocus)
  // 首次引导配置模型后，无需刷新页面即可同步模型下拉
  window.addEventListener('aiops:models-updated', loadConfigs)
})

onBeforeUnmount(() => {
  window.removeEventListener('focus', onWindowFocus)
  window.removeEventListener('aiops:models-updated', loadConfigs)
  window.clearTimeout(memoryToastTimer)
  window.clearTimeout(memoryToastSwapTimer)
  closeStream()
})

// 切换会话时重置记忆角标与提示，避免把上一个会话的注入内容带过来
watch(currentSessionId, () => {
  injectedMemories.value = []
  ignoredMemoryIds.value = []
  memoryToast.value = null
  memoryToastQueue.value = []
})

async function refreshSessions() {
  await chat.refresh()
}

async function loadConfigs() {
  try {
    const [m, p] = await Promise.all([listModels(), listPresets()])
    models.value = m.data
    presets.value = p.data
    // 本地缓存的 Preset 可能已在「Agent 预设」页被删除，失效则清空后走默认项，
    // 否则新建/切换会话时后端会因 Preset 不存在而拒绝
    if (
      selectedPresetId.value &&
      !p.data.some(
        (x) => x.id === selectedPresetId.value && x.origin !== 'studio'
      )
    ) {
      selectedPresetId.value = null
    }
    // 若未手动选择，则默认跟随后端激活项；无激活项时回退列表首项
    // 注意：__auto__ 是合法值（智能调度），不受模型列表缺失影响
    if (
      selectedModelConfigId.value !== '__auto__' &&
      (!selectedModelConfigId.value || !m.data.some((x) => x.id === selectedModelConfigId.value))
    ) {
      selectedModelConfigId.value = m.data.find((x) => x.is_active)?.id ?? m.data[0]?.id ?? '__auto__'
      persistSelection()
    }
    if (!selectedPresetId.value) {
      selectedPresetId.value =
        filteredPresets.value.find((x) => x.is_active)?.id ??
        filteredPresets.value[0]?.id ??
        null
    }
  } catch {
    // 配置接口不可用时静默（错误提示由拦截器统一处理）
  }
  await refreshTeamConfig()
}

// 读取当前账号权限，判断是否可用 Agent 模式（chat.agent）
async function loadAgentPermission() {
  try {
    const res = await fetchMe()
    agentAllowed.value =
      res.data.is_superuser ||
      res.data.permissions.includes('*') ||
      res.data.permissions.includes('chat.agent')
  } catch {
    // 权限接口异常时保持默认可用，具体请求仍由后端实时校验
  }
}

// 多 Agent 开关：无读取权限时静默隐藏提示
async function refreshTeamConfig() {
  try {
    const cfg = await getAgentTeamConfig()
    teamEnabled.value = cfg.data.enabled
    teamTrigger.value = cfg.data.trigger
  } catch {
    teamEnabled.value = false
  }
}

// 切换会话时恢复最近一次团队快照（刷新/切页后仍能看到团队面板）
async function loadLatestTeam(sessionId: string) {
  try {
    const res = await getLatestAgentTeam(sessionId)
    if (currentSessionId.value !== sessionId) return
    if (res.data.team) mergeTeam(res.data.team)
  } catch {
    // 无权限或接口异常时静默，不影响普通对话
  }
}

// 快照全量替换，但保留成员正在流式的实时文本（快照里不含 live）
function mergeTeam(next: AgentTeamState) {
  const previous = teamState.value
  if (previous) {
    next.members.forEach((member) => {
      const old = previous.members.find((item) => item.name === member.name)
      if (old?.live && member.status === 'working') member.live = old.live
    })
  }
  teamState.value = next
}

// 切换会话并加载历史消息；并把顶部配置同步为该会话的实际绑定值
async function selectSession(id: string) {
  // 切走时不断开后端运行，回来后可凭 active-run 重新订阅
  closeStream()
  // 切回会话时恢复该会话自己的运行态：其他会话在跑不影响这里的发送/停止按钮
  activeRunId.value = sessionRunIds[id] ?? null
  sending.value = Boolean(activeRunId.value)
  currentSessionId.value = id
  teamState.value = null
  localStorage.setItem(LAST_SESSION_KEY, id)
  void loadLatestTeam(id)
  const s = sessions.value.find((x) => x.id === id)
  selectedModelConfigId.value = s?.model_config_id ?? '__auto__'
  // 会话未绑定预设（旧数据）时同样展示全局默认，避免看起来像「上次残留」
  const effectivePresetId = s?.preset_id ?? defaultPresetId.value
  selectedPresetId.value = effectivePresetId
  const boundPreset = presets.value.find((x) => x.id === effectivePresetId)
  if (boundPreset) chatMode.value = boundPreset.mode
  persistSelection()
  const res = await listMessages(id)
  messages.value = res.data.map((m) => ({
    id: m.id,
    role: m.role,
    content_blocks: m.content_blocks ?? [],
    time: formatTime(m.created_at),
    elapsedMs: m.duration_ms ?? undefined,
    totalTokens: m.total_tokens ?? undefined,
    promptTokens: m.prompt_tokens ?? undefined,
    completionTokens: m.completion_tokens ?? undefined
  }))
  await resumeActiveRun(id)
  // 切回会话：若该会话有排队消息且当前没有运行，继续发送
  if (!sending.value) await flushQueue()
}

// 刷新页面或从其他页面返回时，若该会话仍有运行中的回答，重新订阅并回放已缓冲事件
async function resumeActiveRun(sessionId: string) {
  try {
    const res = await getActiveRun(sessionId)
    // 等待期间用户可能已切走，避免把运行态/消息写到别的会话上
    if (currentSessionId.value !== sessionId) return
    const runId = res.data.run_id
    if (!runId) {
      // 运行已在后台结束（例如切页期间完成）：清掉本地残留的运行态，恢复可发送状态
      setSessionRun(sessionId, null)
      return
    }
    if (currentRunId === runId) return
    // 用后端记录的真实开始时间恢复计时，刷新页面后不会从 0 重新计时；
    // 后端未返回时回退到本浏览器记录的运行开始时间
    const startedAt =
      typeof res.data.started_at === 'number'
        ? res.data.started_at * 1000
        : recallRunStart(runId) ?? Date.now()
    const assistantMsg = reactive<DisplayMessage>({
      id: `local-assistant-${runId}`,
      role: 'assistant',
      content_blocks: [{ type: 'text', text: '' }],
      streaming: true,
      time: formatTime(new Date(startedAt).toISOString()),
      startedAt
    })
    messages.value.push(assistantMsg)
    setSessionRun(sessionId, runId)
    void chat.refreshRunning()
    openStream(sessionId, runId, assistantMsg)
  } catch {
    // 恢复失败时保留已加载的历史消息
  }
}

// 顶部配置变更：立即写回当前会话（后端每次 run 都读取会话绑定配置）
async function applyConfigToSession() {
  persistSelection()
  if (!currentSessionId.value) return
  const res = await updateSession(currentSessionId.value, {
    model_config_id: selectedModelConfigId.value,
    preset_id: selectedPresetId.value
  })
  const idx = sessions.value.findIndex((x) => x.id === res.data.id)
  if (idx >= 0) sessions.value[idx] = res.data
  ElMessage.success('配置已应用到当前会话')
}

function persistSelection() {
  localStorage.setItem('chat.model_config_id', selectedModelConfigId.value ?? '')
  localStorage.setItem('chat.preset_id', selectedPresetId.value ?? '')
  localStorage.setItem('chat.mode', chatMode.value)
}

// 工作区切换后刷新会话列表，让当前会话绑定的 workspace_dir 保持同步
async function onWorkspaceChanged() {
  await refreshSessions()
}

// 新建会话：模型沿用当前选择，预设固定用全局默认（后端未指定时自动绑定标准模式）
async function handleNewSession() {
  const session = await chat.create('新会话', selectedModelConfigId.value, null)
  await selectSession(session.id)
}

type SendPayload = QueuedPayload
/** 每个会话正在跑的后台 run：切走再切回仍能正确停止，互不覆盖 */
const sessionRunIds = reactive<Record<string, string>>({})

/** 同步某会话的运行态；只影响当前会话的发送/停止按钮 */
function setSessionRun(sessionId: string, runId: string | null) {
  if (runId) sessionRunIds[sessionId] = runId
  else delete sessionRunIds[sessionId]
  if (currentSessionId.value === sessionId) {
    activeRunId.value = runId
    sending.value = Boolean(runId)
  }
}

// 最近一次真实发送的载荷：建议卡片切换模式后原地重跑，避免重复用户消息
const lastSend = ref<{ sessionId: string; payload: SendPayload } | null>(null)
// 输入框：点击建议卡片时同步 Chat/Agent 模式
const chatInputRef = ref<InstanceType<typeof ChatInput> | null>(null)

// 推荐问题点击后直接发送（无需再手动点发送）
function onSuggestSelect(question: string) {
  chatInputRef.value?.sendText(question)
}

// 繁忙时发送的消息进入队列，当前 run 结束后自动依次发送（队列在 store 中，切页不丢）
const currentQueue = computed(() =>
  sendQueue.value.filter((q) => q.sessionId === currentSessionId.value)
)

// 发送：无会话则先建会话；繁忙时排队，空闲时立即发起 run
async function handleSend(payload: SendPayload) {
  // 空模型防护：__auto__ 是合法值（后端调度器兜底），只有 null/undefined 才回退
  if (!selectedModelConfigId.value) {
    if (models.value.length) {
      selectedModelConfigId.value = '__auto__'
      persistSelection()
      ElMessage.info('已使用 Auto 智能调度')
    } else {
      // 模型列表为空 → 弹窗引导用户去设置
      await ElMessageBox.confirm(
        `当前还没有可用的模型配置，请先到「设置」里添加一个模型。\n\n添加完成后回到这里，就能开始对话啦。`,
        '⚠️ 未选择模型',
        {
          confirmButtonText: '前往设置',
          cancelButtonText: '我知道了',
          type: 'warning',
          distinguishCancelAndClose: true,
          showClose: true,
        }
      )
        .then(() => {
          router.push('/settings')
        })
        .catch(() => {})
      return
    }
  }

  // 忙碌判定：正在出流，或后端仍有未结束的运行
  if (sending.value) {
    enqueueSend(payload)
    return
  }
  await doSend(payload)
}

async function handleCancel() {
  const sessionId = currentSessionId.value
  // 优先用当前运行 id；切回会话/刷新后由 sessionRunIds 兜底（之前只认 activeRunId 导致停止无效）
  const runId = activeRunId.value ?? sessionRunIds[sessionId]
  if (!runId || !sessionId) return
  // 立即把 UI 从 streaming 状态拉起，避免用户感到卡顿；后端已改为直接取消后台任务
  // 不用 findLast（需 ES2023 lib），手动倒序查找兼容当前编译目标
  const a = [...messages.value].reverse().find((m) => m.streaming && m.role === 'assistant')
  if (a) a.streaming = false
  setSessionRun(sessionId, null)
  closeStream()
  chat.clearRunning(sessionId)
  try {
    const res = await cancelRun(sessionId, runId)
    if (res.data.ok) {
      ElMessage.info('已停止生成')
      // 后端已落库中断前的部分回复，静默刷新保持两边一致
      void refreshMessagesQuiet(sessionId)
    } else {
      // 运行刚好已结束：以服务端运行态为准
      void chat.refreshRunning()
    }
  } catch {
    // 后端可能已结束（竞态），静默忽略
    void chat.refreshRunning()
  }
  // 取消后不再自动 flush 队列，用户可手动继续
}

function enqueueSend(payload: SendPayload) {
  const preview =
    payload.text.trim() ||
    (payload.images.length ? `[图片] ${payload.images.map((f) => f.name).join('、')}` : '') ||
    payload.attachments.map((f) => f.name).join('、') ||
    '空消息'
  sendQueue.value.push({
    id: `q-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
    sessionId: currentSessionId.value ?? '',
    preview: preview.length > 40 ? `${preview.slice(0, 40)}…` : preview,
    payload
  })
  ElMessage.success('已加入队列，当前回复结束后自动发送')
}

function removeQueued(id: string) {
  sendQueue.value = sendQueue.value.filter((q) => q.id !== id)
}

async function doSend(payload: SendPayload): Promise<boolean> {
  try {
    sending.value = true

    if (!currentSessionId.value) {
      await handleNewSession()
    }
    const sessionId = currentSessionId.value
    // 新的一轮：清空上一次团队面板，等后端 team/created 重新填充
    teamState.value = null
    void refreshTeamConfig()

    // 立即上屏用户消息（乐观渲染）；切换模式重跑时复用上一条消息，不重复上屏
    if (!payload.skipUserMessage) {
      const userBlocks: any[] = []
      if (payload.text) userBlocks.push({ type: 'text', text: payload.text })
      payload.images.forEach((f) =>
        userBlocks.push({ type: 'image', url: URL.createObjectURL(f), name: f.name })
      )
      payload.attachments.forEach((f) => userBlocks.push({ type: 'attachment', name: f.name }))
      messages.value.push({
        id: `local-user-${Date.now()}`,
        role: 'user',
        content_blocks: userBlocks,
        time: formatTime(new Date().toISOString())
      })
      lastSend.value = { sessionId, payload }
    }

    // 记录发送前的记忆基线，run/start 后据此识别本轮自动提取的新记忆
    if (!memoryCacheReady) await loadMemoryCache()
    memoryBaseline = new Set(memoryCache.map((item) => item.id))

    const run = await createRun(sessionId, payload)
    setSessionRun(sessionId, run.data.run_id)
    void chat.refreshRunning()

    // 插入流式中的助手消息占位（必须用 reactive：后续 SSE 增量直接改该对象，
    // 若用普通对象，推理/正文增量不会触发视图更新）
    const startedAt = Date.now()
    rememberRunStart(run.data.run_id, startedAt)
    const assistantMsg = reactive<DisplayMessage>({
      id: `local-assistant-${run.data.run_id}`,
      role: 'assistant',
      content_blocks: [{ type: 'text', text: '' }],
      streaming: true,
      time: formatTime(new Date(startedAt).toISOString()),
      startedAt
    })
    messages.value.push(assistantMsg)

    openStream(sessionId, run.data.run_id, assistantMsg)
    return true
  } catch {
    sending.value = false
    return false
  }
}

// 取出当前会话队首消息继续发送；不同会话的排队消息保留，等切回该会话再发
async function flushQueue() {
  if (sending.value) return
  const index = sendQueue.value.findIndex((q) => q.sessionId === currentSessionId.value)
  if (index < 0) return
  const next = sendQueue.value[index]!
  sendQueue.value.splice(index, 1)
  const ok = await doSend(next.payload)
  // 发送失败时放回队首，避免排队消息凭空消失
  if (!ok) sendQueue.value.splice(index, 0, next)
}

// 建议卡片：切换 Agent 或继续用 Chat，原地重跑同一问题（不重复用户消息）
async function onModeSuggestion(block: any, action: 'switch' | 'chat') {
  if ((block.status ?? 'pending') !== 'pending') return
  if (action === 'switch') {
    if (agentAllowed.value === false) {
      ElMessage.warning('当前账号未开通 Agent 模式（chat.agent），请联系管理员分配权限')
      return
    }
    chatInputRef.value?.setMode('agent')
  }
  const last = lastSend.value
  if (!last || last.sessionId !== currentSessionId.value) {
    ElMessage.info('请重新发送该问题以继续')
    return
  }
  block.status = action === 'switch' ? 'switched' : 'chat'
  const payload: SendPayload = {
    ...last.payload,
    mode: action === 'switch' ? 'agent' : 'chat',
    team: false,
    skipUserMessage: true,
    skipModeGuard: true
  }
  if (sending.value) enqueueSend(payload)
  else await doSend(payload)
}

// ---- SSE 流处理 ----
function openStream(sessionId: string, runId: string, assistantMsg: DisplayMessage) {
  closeStream()
  currentRunId = runId
  const es = new EventSource(runStreamUrl(sessionId, runId))
  eventSource = es

  es.onmessage = (ev) => {
    let event: StreamEvent
    try {
      event = JSON.parse(ev.data)
    } catch {
      return
    }
    handleStreamEvent(event, assistantMsg)

    if (event.event_type === 'run/end') {
      const rawDuration = event.payload?.duration_ms as number | undefined
      finishStream(
        sessionId,
        assistantMsg,
        typeof rawDuration === 'number' && Number.isFinite(rawDuration) ? rawDuration : undefined
      )
    }
  }

  es.onerror = () => {
    // SSE 断线（含后端结束连接）：收尾并刷新消息
    finishStream(sessionId, assistantMsg)
  }
}

function handleStreamEvent(event: StreamEvent, assistantMsg: DisplayMessage) {
  const type = event.event_type
  const payload = event.payload
  const data = (payload ?? {}) as Record<string, any>

  // ---- Auto 调度结果：后端 run/start 回传实际选了哪个模型 + 原因 ----
  if (type === 'run/start') {
    if (data.auto_routed && data.auto_model_name) {
      const m = data.auto_model_name.match(/auto → (.+?) \((.+?) · (.+?)\)/)
      lastAutoChoice.value = m ? `${m[1]} · ${m[3]}` : data.auto_model_name
      lastAutoReason.value = data.auto_reason || ''
      lastAutoChoiceTag.value = data.auto_choice || ''
    }
    // 白盒化：保存本轮实际注入的记忆条目；忽略状态只对当前对话生效
    if (Array.isArray(data.memory_items)) {
      injectedMemories.value = data.memory_items as MemoryItem[]
    }
    memoryDebug.value =
      data.memory_debug && typeof data.memory_debug === 'object'
        ? (data.memory_debug as typeof memoryDebug.value)
        : null
    void detectCapturedMemories()
    return
  }

  // ---- 联网搜索：来源卡片随流式消息展示，正文仍在下方继续输出 ----
  if (type === 'web/search') {
    const results = Array.isArray(data.results) ? data.results : []
    if (!results.length) return
    const existing = assistantMsg.content_blocks.findIndex((b) => b.type === 'web_sources')
    const block = {
      type: 'web_sources',
      items: results,
      provider: data.provider_label ?? ''
    }
    if (existing >= 0) assistantMsg.content_blocks.splice(existing, 1, block as any)
    else assistantMsg.content_blocks.unshift(block as any)
    return
  }
  if (type === 'web/search/error') {
    const message = String(data.message ?? '').trim()
    // grouping：同样的失败连续出现时合并成一条（带计数），避免每条消息都弹一次
    if (message) ElMessage.warning({ message: `联网搜索未生效：${message}`, grouping: true })
    return
  }

  // ---- Chat 模式写任务识别：智能体判断后给出「是否切换 Agent」建议卡片 ----
  if (type === 'mode/suggest') {
    const block = {
      type: 'mode_suggestion',
      reason: data.reason ?? '',
      category: data.category ?? '',
      text: data.text ?? '',
      status: 'pending'
    }
    const textIndex = assistantMsg.content_blocks.findIndex((b) => b.type === 'text')
    if (textIndex >= 0) assistantMsg.content_blocks.splice(textIndex, 0, block)
    else assistantMsg.content_blocks.push(block)
    return
  }

  // ---- 多 Agent 协作事件：只更新团队面板，不进入主气泡 ----
  if (type === 'team/created' || type === 'team/snapshot') {
    if (data.team) mergeTeam(data.team as AgentTeamState)
    return
  }
  // ---- token 用量：每轮模型请求累计，展示「此轮共消耗」 ----
  if (type === 'turn/usage') {
    const delta = Number(data.total_tokens)
    if (Number.isFinite(delta) && delta > 0) {
      assistantMsg.totalTokens = (assistantMsg.totalTokens ?? 0) + delta
    }
    const promptDelta = Number(data.prompt_tokens)
    if (Number.isFinite(promptDelta) && promptDelta > 0) {
      assistantMsg.promptTokens = (assistantMsg.promptTokens ?? 0) + promptDelta
    }
    const completionDelta = Number(data.completion_tokens)
    if (Number.isFinite(completionDelta) && completionDelta > 0) {
      assistantMsg.completionTokens = (assistantMsg.completionTokens ?? 0) + completionDelta
    }
    return
  }
  if (type === 'run/end') {
    if (data.team) mergeTeam(data.team as AgentTeamState)
    // 兜底：迟到连接（run 已结束才订阅）或未走 message/image 事件的图片，从 run/end.final_images 回填
    const finalImages = Array.isArray(data.final_images) ? (data.final_images as any[]) : []
    const existingImgCount = assistantMsg.content_blocks.filter((b) => b.type === 'image').length
    for (let i = existingImgCount; i < finalImages.length; i++) {
      const img = finalImages[i]
      assistantMsg.content_blocks.push({
        type: 'image',
        mimeType: img.mimeType ?? 'image/png',
        data: img.data,
        url: img.url,
      })
    }
    // 兜底：未收到 turn/usage 时用 run/end 汇总值回填
    const usageTotal = Number(data.usage?.total_tokens)
    if (!assistantMsg.totalTokens && Number.isFinite(usageTotal) && usageTotal > 0) {
      assistantMsg.totalTokens = usageTotal
    }
    const usagePrompt = Number(data.usage?.prompt_tokens)
    if (assistantMsg.promptTokens == null && Number.isFinite(usagePrompt) && usagePrompt > 0) {
      assistantMsg.promptTokens = usagePrompt
    }
    const usageCompletion = Number(data.usage?.completion_tokens)
    if (
      assistantMsg.completionTokens == null &&
      Number.isFinite(usageCompletion) &&
      usageCompletion > 0
    ) {
      assistantMsg.completionTokens = usageCompletion
    }
    return
  }
  if (type === 'team/status') {
    if (teamState.value && data.phase) {
      teamState.value.phase = data.phase
      teamState.value.status =
        data.phase === 'completed' ? 'completed' : data.phase === 'failed' ? 'failed' : 'running'
    }
    return
  }
  if (type === 'team_fallback') {
    if (teamState.value) teamState.value.phase = 'failed'
    return
  }
  if (type === 'agent/delta') {
    const member = teamState.value?.members.find((item) => item.name === data.member)
    if (member && typeof data.text === 'string') {
      member.live = `${member.live ?? ''}${data.text}`.slice(-800)
    }
    return
  }
  if (type === 'agent/status') {
    const member = teamState.value?.members.find((item) => item.name === data.member)
    if (member && data.status) {
      member.status = data.status
      member.task_id = data.task_id ?? null
      if (data.status !== 'working') member.live = ''
    }
    return
  }
  if (type === 'task/update') {
    const task = teamState.value?.tasks.find((item) => item.id === data.task_id)
    if (task) {
      if (data.status) task.status = data.status
      if (typeof data.result_preview === 'string') task.result_preview = data.result_preview
      if (typeof data.error === 'string') task.error = data.error
      if (typeof data.duration_ms === 'number') task.duration_ms = data.duration_ms
    }
    return
  }

  if (type === 'message/reasoning/delta') {
    // 推理增量：写入（或新建）推理块，展示在正文之前的可折叠面板
    const delta = extractText(payload)
    let block = assistantMsg.content_blocks.find((b) => b.type === 'reasoning')
    if (!block) {
      block = { type: 'reasoning', text: '' }
      assistantMsg.content_blocks.unshift(block)
    }
    block.text = (block.text ?? '') + delta
  } else if (type === 'message/reset') {
    // 工具调用开始：收回本轮已展示的过程叙述（已转入思考卡片），气泡只留最终回答。
    // 正文块本身也要移除，否则最终回答会写回工具调用之前的旧块，
    // 出现「回答在上、工具调用在下」的顺序颠倒。
    for (let i = assistantMsg.content_blocks.length - 1; i >= 0; i--) {
      if (assistantMsg.content_blocks[i].type === 'text') {
        assistantMsg.content_blocks.splice(i, 1)
      }
    }
  } else if (type === 'message/delta') {
    // 正文增量只续写「消息末尾的正文块」：工具/提问等过程块之后要新建正文块，
    // 保证最终回答出现在工具调用卡片之后（与真实执行顺序一致）。
    const delta = extractText(payload)
    const blocks = assistantMsg.content_blocks
    const tail = blocks.length ? blocks[blocks.length - 1] : undefined
    let block = tail?.type === 'text' ? tail : undefined
    if (!block) {
      block = { type: 'text', text: '' }
      blocks.push(block)
    }
    block.text = (block.text ?? '') + delta
  } else if (type === 'message/image') {
    // 图片生成模型：直接追加图片内容块（前端 blockUrl 处理 data/url）
    const img = (payload ?? {}) as any
    assistantMsg.content_blocks.push({
      type: 'image',
      mimeType: img.mimeType ?? 'image/png',
      data: img.data,
      url: img.url,
    })
  } else if (type === 'tool/call' || type === 'tool/result') {
    // ask_user 的调用过程由提问卡片承载，不再单独显示工具卡片
    if (extractToolName(payload) === 'ask_user') return
    // 工具调用卡片：call 建卡（执行中），result 回填状态、参数与完整结果
    const label = prettyToolName(extractToolName(payload))
    const callId = extractToolCallId(payload)
    if (type === 'tool/call') {
      assistantMsg.content_blocks.push({
        type: 'tool_call',
        name: label,
        tool_name: extractToolName(payload),
        call_id: callId,
        arguments: extractToolArguments(payload),
        status: 'running'
      })
    } else {
      const isError = Boolean(
        typeof payload === 'object' && payload !== null && payload.is_error
      )
      const result = extractToolResult(payload)
      const blocks = assistantMsg.content_blocks
      // 优先按 call_id 配对，兼容仅回传工具名的运行端
      const running =
        (callId
          ? [...blocks]
              .reverse()
              .find((b) => b.type === 'tool_call' && b.call_id === callId)
          : undefined) ??
        [...blocks]
          .reverse()
          .find((b) => b.type === 'tool_call' && b.name === label && b.status === 'running')
      if (running) {
        running.status = isError ? 'error' : 'success'
        running.result = result
        running.is_error = isError
        if (callId) running.call_id = callId
      } else {
        assistantMsg.content_blocks.push({
          type: 'tool_call',
          name: label,
          tool_name: extractToolName(payload),
          call_id: callId,
          status: isError ? 'error' : 'success',
          result,
          is_error: isError
        })
      }
    }
  } else if (type === 'user/ask') {
    // 助手缺少必要信息（如文件名）：插入提问卡片并弹出交互对话框
    const block: ContentBlock = {
      type: 'ask',
      askId: payload?.ask_id ?? '',
      title: payload?.title || '',
      question: payload?.question ?? '',
      placeholder: payload?.placeholder || '',
      suggestions: Array.isArray(payload?.suggestions) ? payload.suggestions : [],
      status: 'pending'
    }
    assistantMsg.content_blocks.push(block)
    openAsk(block)
  } else if (type === 'user/ask/answered') {
    const block = [...assistantMsg.content_blocks]
      .reverse()
      .find((b) => b.type === 'ask' && b.askId === payload?.ask_id)
    const answer = payload?.answer ?? ''
    if (block) {
      block.status = answer ? 'answered' : 'skipped'
      block.answer = answer
    }
  } else if (type === 'user/ask/timeout') {
    const block = [...assistantMsg.content_blocks]
      .reverse()
      .find((b) => b.type === 'ask' && b.askId === payload?.ask_id)
    if (block) block.status = 'timeout'
  } else if (type === 'error') {
    // 模型调用失败：控制台打印完整错误，气泡内保留常驻错误卡片（不随刷新消失）
    const msg =
      typeof payload === 'string'
        ? payload
        : (data.message as string | undefined) || JSON.stringify(payload)
    const detail = typeof data.detail === 'string' ? data.detail : msg
    console.error('[chat] 模型调用失败:', msg, data)
    const existing = assistantMsg.content_blocks.find((b) => b.type === 'error')
    if (existing) {
      existing.text = msg
      existing.detail = detail
      if (typeof data.hint === 'string') existing.hint = data.hint
    } else {
      assistantMsg.content_blocks.push({
        type: 'error',
        text: '模型调用失败',
        detail: msg,
        hint: typeof data.hint === 'string' ? data.hint : ''
      })
    }
  }
  // run/start、turn/end 等事件无需上屏
}

function extractText(payload: any): string {
  if (!payload) return ''
  if (typeof payload === 'string') return payload
  return payload.text ?? payload.delta ?? payload.content ?? ''
}

function extractToolName(payload: any): string {
  if (!payload) return 'unknown'
  if (typeof payload === 'string') return payload
  return payload.name ?? payload.tool ?? payload.full_name ?? 'unknown'
}

// mcp__prometheus-mcp__query → prometheus-mcp · query
function prettyToolName(raw: string): string {
  const m = /^mcp__(.+?)__(.+)$/.exec(raw)
  return m ? `${m[1]} · ${m[2]}` : raw
}

// tool/call 的参数：不同运行端字段名不同，统一收敛到 arguments
function extractToolArguments(payload: any): unknown {
  if (!payload || typeof payload !== 'object') return undefined
  return payload.arguments ?? payload.args ?? payload.input ?? payload.params ?? undefined
}

function extractToolCallId(payload: any): string {
  if (!payload || typeof payload !== 'object') return ''
  return String(payload.call_id ?? payload.callId ?? payload.id ?? '')
}

// tool/result 的完整返回内容：保留全文，由消息卡片折叠展示，避免长 JSON 挤占对话区
function extractToolResult(payload: any): string {
  if (payload == null) return ''
  if (typeof payload === 'string') return payload
  const content = payload.content ?? payload.result ?? payload.output ?? ''
  if (typeof content === 'string') return content
  try {
    return JSON.stringify(content)
  } catch {
    return String(content)
  }
}

function formatTime(iso?: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

// 运行开始时间本地留痕：后端未返回 started_at 时用于刷新后恢复计时。
// 注意不能在流结束/刷新时删除：刷新瞬间 EventSource 会触发 onerror，
// 若在此清理会误删正在运行的那条记录。
const RUN_START_KEY = 'aiops.run.started.map'
const RUN_START_MAX = 30

function readRunStarts(): Record<string, number> {
  try {
    const raw = JSON.parse(localStorage.getItem(RUN_START_KEY) || '{}')
    return raw && typeof raw === 'object' ? raw : {}
  } catch {
    return {}
  }
}

function rememberRunStart(runId: string, startedAt: number) {
  try {
    const map = { ...readRunStarts(), [runId]: startedAt }
    const recent = Object.entries(map)
      .sort((a, b) => b[1] - a[1])
      .slice(0, RUN_START_MAX)
    localStorage.setItem(RUN_START_KEY, JSON.stringify(Object.fromEntries(recent)))
  } catch {
    /* 存储不可用时忽略 */
  }
}

function recallRunStart(runId: string): number | null {
  const value = readRunStarts()[runId]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function finishStream(sessionId: string, assistantMsg: DisplayMessage, durationMs?: number) {
  closeStream()
  // 运行已结束：关闭可能残留的提问弹窗
  activeAskBlock.value = null
  assistantMsg.streaming = false
  // 耗时：优先取后端 run/end 下发值（含推理/工具调用），否则按本地起始时间兜底
  if (typeof durationMs === 'number') {
    assistantMsg.elapsedMs = durationMs
  } else if (assistantMsg.startedAt) {
    assistantMsg.elapsedMs = Date.now() - assistantMsg.startedAt
  }
  if (currentSessionId.value === sessionId) {
    sending.value = false
    activeRunId.value = null
  }
  // 只清理该会话的运行态：其他会话同时在跑时不能被误标为已结束
  delete sessionRunIds[sessionId]
  void chat.refreshRunning()
  // 流结束后以服务端消息为准刷新一次，随后自动发送下一条排队消息
  void refreshMessagesQuiet(sessionId).finally(() => flushQueue())
}

function closeStream() {
  eventSource?.close()
  eventSource = null
  currentRunId = ''
}

async function refreshMessagesQuiet(sessionId: string) {
  try {
    const res = await listMessages(sessionId)
    // 仅当当前仍停留在该会话时覆盖
    if (currentSessionId.value === sessionId) {
      messages.value = res.data.map((m) => ({
        id: m.id,
        role: m.role,
        content_blocks: m.content_blocks ?? [],
        time: formatTime(m.created_at),
        elapsedMs: m.duration_ms ?? undefined,
        totalTokens: m.total_tokens ?? undefined,
        promptTokens: m.prompt_tokens ?? undefined,
        completionTokens: m.completion_tokens ?? undefined
      }))
    }
    refreshSessions()
  } catch {
    // 忽略刷新失败，保留流式渲染结果
  }
}
</script>

<style scoped lang="scss">
.chat-view {
  display: flex;
  gap: 16px;
  height: 100%;
  padding: 12px;
  overflow: hidden;
  box-sizing: border-box;
  background:
    radial-gradient(ellipse at 82% 0%, rgb(224 236 255 / 70%) 0%, transparent 44%),
    linear-gradient(135deg, #f6f9fd 0%, #eef5ff 50%, #f7f4ff 100%);
}

.chat-main {
  position: relative;
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  background:
    radial-gradient(ellipse at 88% 0%, rgb(237 243 255 / 90%) 0%, transparent 42%),
    #f8fafe;
  border: 1px solid rgb(148 163 184 / 14%);
  border-radius: 18px;
  box-shadow:
    0 1px 2px rgb(15 23 42 / 3%),
    0 18px 46px -24px rgb(30 64 175 / 16%);
}

/* ---------- 排队中的消息 ---------- */
.queue-strip {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 20px 0;
  font-size: 12px;
}

.queue-label {
  flex-shrink: 0;
  font-weight: 600;
  color: #b45309;
}

.queue-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 260px;
  padding: 3px 8px 3px 10px;
  color: #78350f;
  background: linear-gradient(135deg, rgb(251 191 36 / 16%), rgb(245 158 11 / 12%));
  border: 1px solid rgb(245 158 11 / 28%);
  border-radius: 999px;
}

.queue-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-remove {
  cursor: pointer;
  opacity: 0.6;
  transition: opacity 0.15s, color 0.15s;

  &:hover {
    color: #dc2626;
    opacity: 1;
  }
}

.queue-tip {
  color: var(--app-text-3);
}

.chat-header {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  padding: 11px 16px;
  margin: 14px 16px 0;
  background: rgb(255 255 255 / 92%);
  border: 1px solid #e8eef9;
  border-radius: 14px;
  box-shadow:
    0 1px 2px rgb(15 23 42 / 3%),
    0 8px 24px -18px rgb(45 83 150 / 30%);
}

.chat-header-left {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.chat-header-icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  color: #fff;
  background: linear-gradient(140deg, #31b9e9 0%, #3879f6 100%);
  border-radius: 12px;
  box-shadow: 0 5px 12px rgb(57 132 246 / 22%);

  svg {
    width: 20px;
    height: 20px;
  }
}

.chat-header-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.chat-title {
  overflow: hidden;
  max-width: 400px;
  font-size: 13.5px;
  font-weight: 650;
  color: #172b4d;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chat-subtitle {
  font-size: 11px;
  color: #8190aa;
}

.chat-header-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

// 工作区 / 预设 / 模型：独立白色胶囊按钮，悬停浮出蓝紫描边
.header-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.header-divider {
  display: none;
}

// 工作区触发器：与两个下拉同高的白色胶囊按钮
.header-tools :deep(.ws-trigger) {
  height: 32px;
  max-width: 160px;
  padding: 0 11px;
  font-size: 12px;
  font-weight: 500;
  color: #647493;
  background: #fff;
  border: 1px solid #e6ecf6;
  border-radius: 9px;
  transition: color 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease;

  &:hover {
    color: #4778f5;
    border-color: rgb(71 120 245 / 34%);
    box-shadow: 0 2px 8px rgb(71 120 245 / 10%);
  }

  &.bound {
    color: #6554d9;
    background: #f6f3ff;
    border-color: #e4ddff;
  }

  .ws-icon {
    color: #6366f1;
  }
}

// 顶部下拉：白色胶囊选择器，图标带浅色圆底
:deep(.header-select .el-select__wrapper) {
  min-height: 32px;
  padding: 3px 10px 3px 4px;
  background: #fff;
  border-radius: 9px;
  box-shadow: 0 0 0 1px #e6ecf6 inset, 0 1px 2px rgb(15 23 42 / 3%);
  transition: box-shadow 0.16s ease, background 0.16s ease;
}

:deep(.header-select .el-select__wrapper:hover) {
  background: #fff;
  box-shadow: 0 0 0 1px rgb(71 120 245 / 34%) inset, 0 2px 8px rgb(71 120 245 / 8%);
}

:deep(.header-select .el-select__wrapper.is-focused) {
  background: #fff;
  box-shadow: 0 0 0 1.5px rgb(71 120 245 / 55%) inset, 0 0 0 3px rgb(71 120 245 / 10%);
}

:deep(.header-select .el-select__prefix) {
  margin-right: 5px;
}

:deep(.header-select .el-select__selected-item) {
  font-size: 12px;
  font-weight: 600;
  color: #263b5c;
}

:deep(.header-select .el-select__placeholder) {
  font-size: 12px;
  font-weight: 500;
  color: #647493;
}

:deep(.header-select .el-select__suffix) {
  margin-left: 4px;
  color: #93a0b4;
}

.header-select-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  font-size: 12px;
  color: #7055eb;
  background: #f2efff;
  border-radius: 7px;
}

.model-select .header-select-icon {
  color: #3479e8;
  background: #edf4ff;
}

// 下拉弹层挂载在 body 上，样式见文件末尾的全局样式块


.team-hint {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 32px;
  padding: 0 11px;
  font-size: 12px;
  font-weight: 500;
  line-height: 18px;
  color: #6554d9;
  white-space: nowrap;
  background: #f4f1ff;
  border: 1px solid #e6e0ff;
  border-radius: 9px;

  .el-icon {
    font-size: 12px;
  }
}

.team-panel-wrap {
  flex: none;
  padding: 10px 16px 0;
}

/* 顶部会话控制区：窄屏换行，标题优先保留 */
@media (max-width: 1280px) {
  .chat-title {
    max-width: 340px;
  }

  .header-select.model-select {
    width: 180px !important;
  }
}

@media (max-width: 1024px) {
  .chat-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .chat-header-right {
    width: 100%;
  }

  .chat-title {
    max-width: 62vw;
  }
}
</style>

<!-- 顶部下拉弹层挂载在 body 上，必须使用非 scoped 样式（写在 scoped 内会被错误展开） -->
<style lang="scss">
.chat-header-popper.el-select__popper {
  min-width: 300px !important;
  max-width: 360px;
  padding: 6px;
  background: #fff;
  border: 1px solid rgb(148 163 184 / 16%);
  border-radius: 12px;
  box-shadow: 0 12px 32px rgb(15 23 42 / 12%);

  .el-select-dropdown__item {
    height: auto;
    min-height: 36px;
    padding: 8px 11px;
    margin: 2px 0;
    font-size: 13px;
    font-weight: 500;
    line-height: 1.4;
    color: #1e293b;
    border-radius: 8px;
    transition: background 0.14s ease, color 0.14s ease;
  }

  .el-select-dropdown__item:hover {
    background: rgb(91 76 240 / 6%);
  }

  .el-select-dropdown__item.is-selected {
    font-weight: 600;
    color: #5b4cf0;
    background: rgb(91 76 240 / 9%);
  }

  // 模型选项：名称 + provider/model 副标题
  .header-opt {
    display: flex;
    flex-direction: column;
    gap: 1px;
    min-width: 0;
  }

  .header-opt-name {
    overflow: hidden;
    font-size: 13px;
    font-weight: 500;
    color: #1e293b;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .header-opt-meta {
    overflow: hidden;
    font-size: 11px;
    color: #94a3b8;
    text-overflow: ellipsis;
    white-space: nowrap;
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .auto-tag {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 16px;
    height: 12px;
    font-size: 9px;
    font-weight: 700;
    line-height: 1;
    border-radius: 3px;
    flex-shrink: 0;
    color: #fff;
    letter-spacing: 0;

    &--fast    { background: #22c55e; }  // 绿 = 快
    &--strong  { background: #f97316; }  // 橙 = 强推理
    &--visual  { background: #a855f7; }  // 紫 = 视觉
    &--default { background: #64748b; }  // 灰 = 默认
  }

  .auto-reason {
    color: #64748b;
    flex-shrink: 1;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .el-select-dropdown__item.is-selected .header-opt-name {
    color: #5b4cf0;
  }
}

/* ---------- 记忆角标 ---------- */
.memory-badge {
  display: inline-flex;
  flex-shrink: 0;
  gap: 6px;
  align-items: center;
  height: 26px;
  padding: 0 10px;
  margin-left: 2px;
  font-family: inherit;
  font-size: 11.5px;
  font-weight: 600;
  color: #64748b;
  cursor: pointer;
  background: rgb(148 163 184 / 9%);
  border: 1px solid rgb(148 163 184 / 18%);
  border-radius: 999px;
  transition: color 0.18s ease, background 0.18s ease, border-color 0.18s ease,
    box-shadow 0.18s ease;

  &:hover {
    color: #4338ca;
    background: rgb(99 102 241 / 10%);
    border-color: rgb(99 102 241 / 26%);
    box-shadow: 0 4px 12px rgb(99 102 241 / 12%);
  }

  &.active {
    color: #4338ca;
    background: linear-gradient(135deg, rgb(99 102 241 / 12%), rgb(168 85 247 / 10%));
    border-color: rgb(99 102 241 / 24%);
  }

  .memory-badge-icon {
    font-size: 13px;
    line-height: 1;
  }
}

/* ---------- 无感记忆提示 ---------- */
.memory-toast {
  position: absolute;
  bottom: 154px;
  left: 50%;
  z-index: 40;
  display: flex;
  gap: 8px;
  align-items: center;
  max-width: min(680px, calc(100% - 48px));
  padding: 8px 12px 8px 11px;
  font-size: 12px;
  background: rgb(255 255 255 / 94%);
  border: 1px solid rgb(99 102 241 / 18%);
  border-radius: 999px;
  box-shadow:
    0 12px 34px rgb(79 70 229 / 14%),
    inset 0 1px 0 rgb(255 255 255 / 70%);
  backdrop-filter: blur(10px);
  transform: translateX(-50%);
}

.memory-toast-glow {
  flex-shrink: 0;
  font-size: 14px;
  animation: memory-glow 2.2s ease-in-out infinite;
}

.memory-toast-text {
  overflow: hidden;
  color: #64748b;
  text-overflow: ellipsis;
  white-space: nowrap;

  strong {
    font-weight: 600;
    color: #1e293b;
  }
}

.memory-toast-chip {
  flex-shrink: 0;
  padding: 2px 7px;
  font-size: 10px;
  font-weight: 600;
  color: #6d28d9;
  background: rgb(124 58 237 / 10%);
  border-radius: 999px;
}

.memory-toast-enter-active,
.memory-toast-leave-active {
  transition: opacity 0.28s ease, transform 0.28s cubic-bezier(0.22, 1, 0.36, 1);
}

.memory-toast-enter-from,
.memory-toast-leave-to {
  opacity: 0;
  transform: translate(-50%, 10px) scale(0.96);
}

@keyframes memory-glow {
  0%,
  100% {
    opacity: 0.85;
    transform: scale(1);
  }

  50% {
    opacity: 1;
    transform: scale(1.16);
  }
}

/* ---------- 记忆抽屉 ---------- */
.memory-drawer.el-drawer {
  border-radius: 20px 0 0 20px;
  box-shadow: -18px 0 48px rgb(15 23 42 / 16%);

  .el-drawer__body {
    display: flex;
    flex-direction: column;
    height: 100%;
    padding: 0;
    overflow: hidden;
  }
}

.memory-drawer-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: linear-gradient(180deg, #fbfcfe 0%, #f7f9fc 100%);
}

.memory-drawer-head {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 20px 20px 16px;
  background: rgb(255 255 255 / 70%);
  border-bottom: 1px solid rgb(148 163 184 / 14%);
}

.memory-drawer-orb {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 42px;
  height: 42px;
  font-size: 20px;
  background: linear-gradient(135deg, rgb(99 102 241 / 16%), rgb(168 85 247 / 12%));
  border-radius: 14px;
}

.memory-drawer-title {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;

  strong {
    font-size: 15px;
    font-weight: 700;
    color: #1e293b;
  }

  small {
    font-size: 11px;
    color: #94a3b8;
  }
}

.memory-drawer-close {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 28px;
  height: 28px;
  color: #94a3b8;
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 8px;
  transition: all 0.16s ease;

  &:hover {
    color: #475569;
    background: rgb(148 163 184 / 12%);
  }
}

.memory-drawer-body {
  flex: 1;
  padding: 16px 16px 8px;
  overflow-y: auto;
}

.memory-drawer-list {
  position: relative;
}

.memory-drawer-empty {
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: center;
  padding: 60px 24px;
  text-align: center;

  .memory-empty-orb {
    display: grid;
    place-items: center;
    width: 54px;
    height: 54px;
    margin-bottom: 4px;
    font-size: 25px;
    background: linear-gradient(135deg, rgb(99 102 241 / 12%), rgb(168 85 247 / 10%));
    border-radius: 18px;
  }

  strong {
    font-size: 13.5px;
    font-weight: 600;
    color: #475569;
  }

  p {
    max-width: 260px;
    margin: 0;
    font-size: 11.5px;
    line-height: 1.65;
    color: #94a3b8;
  }
}

.memory-drawer-item {
  padding: 13px 14px;
  margin-bottom: 10px;
  background: #fff;
  border: 1px solid rgb(148 163 184 / 15%);
  border-radius: 14px;
  box-shadow: 0 4px 14px rgb(15 23 42 / 4%);
  transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;

  &:hover {
    border-color: rgb(99 102 241 / 24%);
    box-shadow: 0 8px 22px rgb(79 70 229 / 8%);
    transform: translateY(-1px);
  }
}

.memory-item-top {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 6px;
}

.memory-cat {
  padding: 2px 7px;
  font-size: 10px;
  font-weight: 700;
  color: #4338ca;
  background: rgb(99 102 241 / 10%);
  border-radius: 999px;
}

.cat-preference .memory-cat {
  color: #7c3aed;
  background: rgb(124 58 237 / 10%);
}

.cat-instruction .memory-cat {
  color: #b45309;
  background: rgb(245 158 11 / 12%);
}

.memory-source {
  font-size: 10px;
  color: #94a3b8;
}

.memory-score {
  margin-left: auto;
  font-size: 10px;
  color: #6366f1;
}

.memory-content {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.65;
  color: #334155;
  word-break: break-word;
}

.memory-item-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
  margin-top: 10px;

  button {
    display: inline-flex;
    gap: 3px;
    align-items: center;
    height: 24px;
    padding: 0 9px;
    font-family: inherit;
    font-size: 10.5px;
    font-weight: 500;
    color: #64748b;
    cursor: pointer;
    background: transparent;
    border: 1px solid rgb(148 163 184 / 20%);
    border-radius: 7px;
    transition: all 0.16s ease;

    &:hover {
      color: #4338ca;
      background: rgb(99 102 241 / 7%);
      border-color: rgb(99 102 241 / 22%);
    }

    &.danger:hover {
      color: #dc2626;
      background: rgb(239 68 68 / 7%);
      border-color: rgb(239 68 68 / 22%);
    }
  }
}

.memory-drawer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 20px 16px;
  font-size: 10.5px;
  line-height: 1.5;
  color: #94a3b8;
  border-top: 1px solid rgb(148 163 184 / 14%);
}

.memory-center-link {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 2px;
  padding: 0;
  font-size: 11px;
  color: #6366f1;
  cursor: pointer;
  background: none;
  border: 0;
}

.memory-row-enter-active,
.memory-row-leave-active {
  transition: opacity 0.24s ease, transform 0.24s ease;
}

.memory-row-enter-from,
.memory-row-leave-to {
  opacity: 0;
  transform: translateX(12px);
}

.memory-row-leave-active {
  position: absolute;
  width: calc(100% - 32px);
}

@media (max-width: 960px) {
  .memory-badge .memory-badge-text {
    display: none;
  }

  .memory-badge {
    padding: 0 8px;
  }
}
</style>
