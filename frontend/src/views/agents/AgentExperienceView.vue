<template>
  <div
    class="xp-page"
    @dragenter.prevent="dragDepth = 1"
    @dragover.prevent
    @dragleave.prevent="onDragLeave"
    @drop.prevent="onDrop"
  >
    <div class="xp-aura xp-aura--a" />
    <div class="xp-aura xp-aura--b" />

    <!-- 顶部 -->
    <header class="xp-head">
      <div class="head-left">
        <button class="back-btn" type="button" @click="goBack">
          <el-icon><ArrowLeft /></el-icon>
          <span class="back-text">返回工坊</span>
        </button>
        <span class="head-divider" />
        <span class="head-avatar">
          <img v-if="avatarUrl" :src="avatarUrl" alt="" />
          <template v-else>{{ iconText }}</template>
        </span>
        <div class="head-meta">
          <strong>{{ agentName }}</strong>
          <small>在线 · 随时为你服务</small>
        </div>
      </div>
      <div class="head-actions">
        <label class="think-toggle">
          <span>🧠 思考过程</span>
          <el-switch
            v-model="thinkingEnabled"
            size="small"
            aria-label="思考过程开关"
          />
        </label>
        <el-tooltip content="清除当前对话" placement="bottom">
          <button
            class="clear-btn"
            type="button"
            :disabled="!messages.length && !sessionId"
            @click="clearConversation"
          >
            🧹
          </button>
        </el-tooltip>
      </div>
    </header>

    <!-- 对话区 -->
    <main ref="scrollRef" class="xp-main">
      <div v-if="loading" class="xp-state">
        <el-icon class="spin"><Loading /></el-icon>
        正在加载智能体…
      </div>
      <div v-else-if="loadError" class="xp-state error">
        {{ loadError }}
        <el-button text type="primary" @click="loadAgent">重试</el-button>
      </div>

      <template v-else>
        <!-- 空状态 -->
        <section v-if="!messages.length" class="xp-empty">
          <div class="orb-stage">
            <span class="orb-halo" />
            <span class="orb-ring" />
            <span class="orb">
              <img v-if="avatarUrl" :src="avatarUrl" alt="" />
              <template v-else>{{ iconText }}</template>
            </span>
          </div>
          <h1>👋 我是您的「{{ agentName }}」，已就绪。</h1>
          <p class="welcome-sub">
            {{ welcomeText }}
          </p>
          <div class="quick-row">
            <button
              v-for="item in quickPrompts"
              :key="item.label"
              type="button"
              class="quick-chip"
              :disabled="sending"
              @click="sendPrompt(item.text)"
            >
              <span>{{ item.emoji }}</span>
              {{ item.label }}
            </button>
          </div>
        </section>

        <!-- 消息列表 -->
        <section v-else class="msg-list">
          <div
            v-for="(msg, index) in messages"
            :key="msg.id"
            class="msg-row"
            :class="msg.role"
          >
            <span v-if="msg.role === 'assistant'" class="mini-avatar">
              <img v-if="avatarUrl" :src="avatarUrl" alt="" />
              <template v-else>{{ iconText }}</template>
            </span>

            <div class="msg-body">
              <div v-if="msg.role === 'user'" class="bubble user">
                <div class="user-text">{{ msg.content }}</div>
                <div v-if="msg.fileNames?.length" class="bubble-files">
                  <span v-for="name in msg.fileNames" :key="name">📎 {{ name }}</span>
                </div>
              </div>

              <template v-else>
                <div v-if="thinkingEnabled && msg.thinking" class="think-card">
                  <button
                    type="button"
                    class="think-head"
                    :disabled="!msg.thinking.doneAt"
                    @click="toggleThinking(msg)"
                  >
                    <span class="think-title">
                      <el-icon v-if="!msg.thinking.doneAt" class="spin"><Loading /></el-icon>
                      <template v-if="!msg.thinking.doneAt">🧠 正在推理...</template>
                      <template v-else>
                        已深度思考 (耗时 {{ thinkingSeconds(msg) }} 秒)
                      </template>
                    </span>
                    <el-icon
                      v-if="msg.thinking.doneAt"
                      class="think-chevron"
                      :class="{ open: msg.thinking.expanded }"
                    >
                      <ArrowDown />
                    </el-icon>
                  </button>
                  <el-collapse-transition>
                    <div v-show="msg.thinking.expanded" class="think-body">
                      <p v-if="msg.thinking.reasoning">{{ msg.thinking.reasoning }}</p>
                      <p v-else-if="!msg.thinking.doneAt" class="think-loading">
                        正在理解问题、检索上下文并组织回答…
                      </p>
                      <p v-else>已完成意图理解、上下文检索与工具编排。</p>
                    </div>
                  </el-collapse-transition>
                </div>

                <div class="bubble ai">
                  <div class="md-body" v-html="renderMarkdown(msg.content)" />
                  <span
                    v-if="sending && index === messages.length - 1"
                    class="caret"
                    aria-hidden="true"
                  />
                </div>

                <button
                  v-if="thinkingEnabled && msg.thinking?.doneAt"
                  type="button"
                  class="cot-trace-btn"
                  @click="openDeepTrace(msg)"
                >
                  🔍 查看深度思考轨迹
                </button>
              </template>

              <div
                v-if="msg.role === 'assistant' && msg.content && !(sending && index === messages.length - 1)"
                class="ai-actions"
              >
                <button
                  type="button"
                  :class="{ active: msg.rating === 1 }"
                  title="回答有帮助"
                  @click="rateMessage(msg, 1)"
                >
                  👍
                </button>
                <button
                  type="button"
                  :class="{ active: msg.rating === -1 }"
                  title="回答没帮助"
                  @click="rateMessage(msg, -1)"
                >
                  👎
                </button>
                <button type="button" :disabled="!msg.runId" @click="openTrace(msg)">
                  <el-icon><DataAnalysis /></el-icon>
                  执行轨迹
                </button>
                <button type="button" @click="copyMessage(msg)">
                  📋 复制
                </button>
              </div>
            </div>

            <span v-if="msg.role === 'user'" class="mini-avatar user">我</span>
          </div>

          <p v-if="sendError" class="send-error">{{ sendError }}</p>
        </section>
      </template>
    </main>

    <!-- 输入区 -->
    <footer class="xp-composer">
      <div class="composer-inner">
        <div v-if="dragDepth > 0" class="drop-mask">
          <span>松开即可添加文件</span>
        </div>

        <div v-if="attachments.length" class="file-list">
          <div v-for="item in attachments" :key="item.id" class="file-card">
            <img v-if="item.isImage" :src="item.preview" alt="" />
            <span v-else class="file-icon">📄</span>
            <div class="file-meta">
              <strong>{{ item.file.name }}</strong>
              <small>{{ sizeText(item.file.size) }}</small>
            </div>
            <button
              type="button"
              class="file-del"
              aria-label="移除文件"
              @click="removeAttachment(item.id)"
            >
              ❌
            </button>
          </div>
        </div>

        <div class="input-row">
          <textarea
            ref="inputRef"
            v-model="input"
            rows="1"
            placeholder="输入你的问题，开启对话..."
            :disabled="sending"
            @input="autoGrow"
            @keydown="onKeydown"
            @paste="onPaste"
          />
          <button
            type="button"
            class="send-btn"
            :disabled="!canSend"
            :aria-label="sending ? '正在生成' : '发送'"
            @click="send()"
          >
            <el-icon v-if="sending" class="spin"><Loading /></el-icon>
            <el-icon v-else><Promotion /></el-icon>
          </button>
        </div>
        <p class="composer-hint">
          Enter 发送 · Shift + Enter 换行 · 支持拖拽 / 粘贴文件与图片（最多 6 个，单个 ≤ 20MB）
        </p>
      </div>
    </footer>

    <!-- 执行轨迹抽屉 -->
    <el-drawer
      v-model="traceOpen"
      title="执行轨迹"
      size="min(540px, 92vw)"
      append-to-body
      class="trace-drawer"
    >
      <div v-if="traceLoading" class="trace-state">
        <el-icon class="spin"><Loading /></el-icon>
        正在读取执行轨迹…
      </div>
      <div v-else-if="traceError" class="trace-state error">{{ traceError }}</div>
      <div v-else-if="!traceData || !traceData.rounds?.length" class="trace-state">
        本轮暂无可展示的执行轨迹
      </div>
      <div v-else class="trace-body">
        <div class="trace-summary">
          <div><span>状态</span><strong>{{ traceData.status === 'ok' ? '成功' : traceData.status }}</strong></div>
          <div><span>轮次</span><strong>{{ traceData.round_count }}</strong></div>
          <div><span>工具调用</span><strong>{{ traceData.tool_call_count }}</strong></div>
          <div><span>总耗时</span><strong>{{ durationText(traceData.duration_ms) }}</strong></div>
        </div>

        <div v-for="round in traceData.rounds" :key="round.index" class="trace-round">
          <div class="round-head">
            <b>第 {{ round.index + 1 }} 轮</b>
            <small>{{ round.model }} · {{ durationText(round.duration_ms) }}</small>
          </div>
          <div v-for="step in round.steps" :key="step.seq" class="trace-step">
            <span class="step-dot" :class="step.status" />
            <div class="step-main">
              <div class="step-title">
                <strong>{{ step.title }}</strong>
                <small>{{ durationText(step.duration_ms) }}</small>
              </div>
              <pre v-if="step.content" class="step-content">{{ step.content }}</pre>
            </div>
          </div>
        </div>
      </div>
    </el-drawer>

    <!-- 深度思考轨迹（演示链路） -->
    <el-drawer
      v-model="deepOpen"
      title="深度思考轨迹"
      size="min(460px, 92vw)"
      append-to-body
    >
      <div class="cot-summary">
        <span class="cot-summary-icon">🧠</span>
        <div>
          <strong>已完成深度思考</strong>
          <small>意图 → 知识库 → 插件 → 回答</small>
        </div>
      </div>
      <ol class="cot-timeline">
        <li v-for="(step, index) in deepSteps" :key="step.title" class="cot-step">
          <span class="cot-line" v-if="index < deepSteps.length - 1" />
          <span class="cot-dot" :class="{ done: true, current: index === deepSteps.length - 1 }" />
          <div class="cot-step-main">
            <div class="cot-step-head">
              <strong>{{ step.title }}</strong>
              <small>{{ step.duration }}</small>
            </div>
            <p>{{ step.desc }}</p>
            <div v-if="step.tags?.length" class="cot-tags">
              <span v-for="tag in step.tags" :key="tag">{{ tag }}</span>
            </div>
          </div>
        </li>
      </ol>
      <p class="cot-note">
        链路为演示数据，用于展示智能体从理解问题到生成回答的完整过程；真实执行明细请查看回答下方的「执行轨迹」。
      </p>
    </el-drawer>

    <!-- 点踩原因 -->
    <el-dialog
      v-model="downOpen"
      title="告诉我们哪里不满意"
      width="min(430px, 92vw)"
      append-to-body
    >
      <p class="down-tip">选择原因（可多选），帮助智能体持续改进。</p>
      <el-checkbox-group v-model="downReasons" class="down-group">
        <el-checkbox value="回答不准确" label="回答不准确" />
        <el-checkbox value="回答不完整" label="回答不完整" />
        <el-checkbox value="答非所问" label="答非所问" />
        <el-checkbox value="响应太慢" label="响应太慢" />
      </el-checkbox-group>
      <el-input
        v-model="downNote"
        type="textarea"
        :rows="3"
        maxlength="120"
        show-word-limit
        placeholder="补充说明（选填）"
      />
      <template #footer>
        <el-button @click="downOpen = false">取消</el-button>
        <el-button type="primary" :loading="feedbackSaving" @click="submitDownFeedback">
          提交反馈
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowDown,
  ArrowLeft,
  DataAnalysis,
  Loading,
  Promotion
} from '@element-plus/icons-vue'
import MarkdownIt from 'markdown-it'

import { getAgent, type AgentDeployment } from '@/api/agents'
import {
  createRun,
  createSession,
  deleteSession,
  listMessages,
  runStreamUrl
} from '@/api/chat'
import { getRunTrajectory } from '@/api/traces'
import type { RunTrajectory, StreamEvent } from '@/types'

interface ThinkingState {
  startedAt: number
  doneAt: number | null
  expanded: boolean
  reasoning: string
}

interface DisplayMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  runId?: string
  rating?: 1 | -1
  fileNames?: string[]
  thinking?: ThinkingState
}

/** 刷新后用于恢复对话与进行中的推理 */
interface PersistedExperience {
  sessionId: string | null
  messages: DisplayMessage[]
  pendingRun: { runId: string; messageId: string } | null
}

interface DeepStep {
  title: string
  desc: string
  duration: string
  tags?: string[]
}

interface AttachmentItem {
  id: string
  file: File
  isImage: boolean
  preview: string
}

const MAX_FILES = 6
const MAX_SIZE = 20 * 1024 * 1024
const THINKING_KEY = 'agent-experience-thinking'
const STORAGE_PREFIX = 'agent-experience:'
const MAX_PERSIST_MESSAGES = 40
const ALLOWED_EXT = [
  'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx',
  'txt', 'md', 'csv', 'json', 'log', 'html',
  'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'
]

const route = useRoute()
const router = useRouter()
const agentId = String(route.params.agentId || '')
const storageKey = `${STORAGE_PREFIX}${agentId}`

const md = new MarkdownIt({ html: false, linkify: true, breaks: true })
md.renderer.rules.link_open = (tokens, idx, options, _env, self) => {
  tokens[idx].attrSet('target', '_blank')
  tokens[idx].attrSet('rel', 'noopener noreferrer')
  return self.renderToken(tokens, idx, options)
}

const agent = ref<AgentDeployment | null>(null)
const loading = ref(true)
const loadError = ref('')

const messages = ref<DisplayMessage[]>([])
const sessionId = ref<string | null>(null)
const input = ref('')
const sending = ref(false)
const sendError = ref('')
const attachments = ref<AttachmentItem[]>([])
const dragDepth = ref(0)
const scrollRef = ref<HTMLElement | null>(null)
const inputRef = ref<HTMLTextAreaElement | null>(null)

const traceOpen = ref(false)
const traceLoading = ref(false)
const traceError = ref('')
const traceData = ref<RunTrajectory | null>(null)

// 思考过程全局开关：localStorage 持久化，默认开启
const thinkingEnabled = ref(localStorage.getItem(THINKING_KEY) !== '0')
const deepOpen = ref(false)
const deepMessage = ref<DisplayMessage | null>(null)

const downOpen = ref(false)
const downReasons = ref<string[]>([])
const downNote = ref('')
const feedbackSaving = ref(false)
let downTarget: DisplayMessage | null = null

let eventSource: EventSource | null = null
let streamFinished = false
let persistTimer: number | undefined
let reconnectingMessageId: string | null = null
let replayReceived = false

/** 进行中的 run，用于刷新后重连 SSE 继续渲染 */
const pendingRun = ref<{ runId: string; messageId: string } | null>(null)

const agentName = computed(
  () => agent.value?.appearance?.assistant_name || agent.value?.name || '智能体'
)
const avatarUrl = computed(() => agent.value?.appearance?.avatar || '')
const iconText = computed(() => agent.value?.appearance?.icon || agentName.value.slice(0, 1) || '🤖')
const welcomeText = computed(
  () =>
    agent.value?.appearance?.welcome ||
    agent.value?.description ||
    '把问题交给我，我们一起把它解决。'
)
const canSend = computed(
  () => !sending.value && (!!input.value.trim() || attachments.value.length > 0)
)

const quickPrompts = [
  { emoji: '📄', label: '上传文件测试', text: '请告诉我还支持上传哪些格式的文件，以及如何用文件向你提问？' },
  { emoji: '🧭', label: '测测边界', text: '遇到你无法回答的问题时，你会怎么处理？' },
  { emoji: '✨', label: '介绍一下你的能力', text: '请用三点介绍你的能力和适合的使用场景。' }
]

const deepTotal = computed(() => {
  const thinking = deepMessage.value?.thinking
  if (thinking?.doneAt) {
    return Math.max(0.6, (thinking.doneAt - thinking.startedAt) / 1000)
  }
  return 2.4
})

// 深度思考链路：演示数据，用于展示意图 → 知识库 → 插件 → 回答
const deepSteps = computed<DeepStep[]>(() => {
  const total = deepTotal.value
  return [
    {
      title: '意图识别',
      desc: '解析问题目标，判断是否需要知识库检索或工具调用。',
      duration: `${(total * 0.18).toFixed(1)}s`,
      tags: ['问题分类', '槽位提取']
    },
    {
      title: '知识库检索',
      desc: '在已绑定的知识库中召回与问题最相关的内容。',
      duration: `${(total * 0.32).toFixed(1)}s`,
      tags: [agent.value?.preset_kb_name || '平台知识库']
    },
    {
      title: '插件 / MCP 调用',
      desc: '按需调用已绑定的插件或 MCP 工具补全实时数据。',
      duration: `${(total * 0.28).toFixed(1)}s`,
      tags: ['工具编排']
    },
    {
      title: '生成回答',
      desc: '汇总上下文与工具结果，组织语言输出最终答案。',
      duration: `${(total * 0.22).toFixed(1)}s`
    }
  ]
})

async function loadAgent() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getAgent(agentId)
    agent.value = res.data
  } catch {
    loadError.value = '智能体加载失败，请返回工坊重试。'
  } finally {
    loading.value = false
  }
}

function goBack() {
  router.push('/agents')
}

function renderMarkdown(text: string) {
  return md.render(text || '')
}

function renderId(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

function scrollToBottom() {
  nextTick(() => {
    const el = scrollRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

/** 仅当用户停留在底部附近时跟随推理增量，避免打断向上翻阅 */
function followStream() {
  const el = scrollRef.value
  if (!el) return
  if (el.scrollHeight - el.scrollTop - el.clientHeight < 140) scrollToBottom()
}

/* ---------------- 刷新恢复 ---------------- */
function persistSnapshot() {
  if (persistTimer !== undefined) {
    window.clearTimeout(persistTimer)
    persistTimer = undefined
  }
  try {
    const snapshot: PersistedExperience = {
      sessionId: sessionId.value,
      messages: messages.value.slice(-MAX_PERSIST_MESSAGES),
      pendingRun: pendingRun.value
    }
    sessionStorage.setItem(storageKey, JSON.stringify(snapshot))
  } catch {
    /* 存储不可用或超出配额时不影响正常对话 */
  }
}

function schedulePersist() {
  if (persistTimer !== undefined) window.clearTimeout(persistTimer)
  persistTimer = window.setTimeout(persistSnapshot, 120)
}

function restoreSnapshot() {
  let snapshot: PersistedExperience | null = null
  try {
    const raw = sessionStorage.getItem(storageKey)
    if (raw) snapshot = JSON.parse(raw) as PersistedExperience
  } catch {
    sessionStorage.removeItem(storageKey)
  }
  if (!snapshot || !Array.isArray(snapshot.messages)) return

  sessionId.value = snapshot.sessionId || null
  messages.value = snapshot.messages.map((item) => ({
    ...item,
    content: typeof item.content === 'string' ? item.content : '',
    thinking: item.thinking
      ? { ...item.thinking, reasoning: item.thinking.reasoning || '' }
      : undefined
  }))

  const pending = snapshot.pendingRun
  const target = pending
    ? messages.value.find((item) => item.id === pending.messageId)
    : null
  if (pending && snapshot.sessionId && target) {
    // 重连会从 backlog 重放全部增量，先清空避免内容重复
    target.content = ''
    if (target.thinking) {
      target.thinking.reasoning = ''
      target.thinking.doneAt = null
      target.thinking.expanded = true
    }
    pendingRun.value = pending
    sending.value = true
    reconnectingMessageId = target.id
    replayReceived = false
    openStream(snapshot.sessionId, pending.runId, target.id)
    return
  }

  // 仅恢复历史：上次未结束的思考卡标记完成，避免一直显示“正在思考”
  messages.value.forEach((message) => {
    if (message.thinking && !message.thinking.doneAt) {
      message.thinking.doneAt = message.thinking.startedAt
      message.thinking.expanded = false
    }
  })
  scrollToBottom()
}

/** SSE 重连失败（run 已过期）时，用服务端消息兜底恢复最终回答 */
async function hydrateFromServer(localMessageId: string) {
  const sid = sessionId.value
  if (!sid) return
  try {
    const res = await listMessages(sid)
    const restored: DisplayMessage[] = res.data
      .filter((item) => item.role === 'user' || item.role === 'assistant')
      .map((item) => {
        const blocks = item.content_blocks || []
        // 推理块单独还原到思考卡片，正文只保留非推理内容
        const reasoning = blocks
          .filter((block) => block.type === 'reasoning')
          .map((block) => block.text || '')
          .filter(Boolean)
          .join('')
        const content = blocks
          .filter((block) => block.type !== 'reasoning')
          .map((block) => block.text || '')
          .filter(Boolean)
          .join('')
        return {
          id: item.id,
          role: item.role as 'user' | 'assistant',
          content,
          thinking: reasoning
            ? {
                startedAt: Date.now(),
                doneAt: Date.now(),
                expanded: false,
                reasoning
              }
            : undefined
        }
      })
    if (!restored.length) return
    const localThinking = messages.value.find((item) => item.id === localMessageId)?.thinking
    if (localThinking) {
      const lastAssistant = [...restored].reverse().find((item) => item.role === 'assistant')
      if (lastAssistant) {
        lastAssistant.thinking = {
          ...localThinking,
          reasoning: lastAssistant.thinking?.reasoning || localThinking.reasoning,
          doneAt: localThinking.doneAt ?? Date.now(),
          expanded: false
        }
      }
    }
    messages.value = restored
    scrollToBottom()
    persistSnapshot()
  } catch {
    /* 服务端也不可用时保留本地快照 */
  }
}

function autoGrow() {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 180)}px`
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void send()
  }
}

/* ---------------- 附件 ---------------- */
function addFiles(files: File[]) {
  for (const file of files) {
    if (attachments.value.length >= MAX_FILES) {
      ElMessage.warning(`最多添加 ${MAX_FILES} 个文件`)
      break
    }
    if (file.size > MAX_SIZE) {
      ElMessage.warning(`${file.name} 超过 20MB，已跳过`)
      continue
    }
    const ext = file.name.split('.').pop()?.toLowerCase() || ''
    if (ext && !ALLOWED_EXT.includes(ext)) {
      ElMessage.warning(`${file.name} 格式不支持`)
      continue
    }
    const isImage = file.type.startsWith('image/')
    attachments.value.push({
      id: renderId('file'),
      file,
      isImage,
      preview: isImage ? URL.createObjectURL(file) : ''
    })
  }
}

function removeAttachment(id: string) {
  const index = attachments.value.findIndex((item) => item.id === id)
  if (index < 0) return
  const item = attachments.value[index]
  if (item.preview) URL.revokeObjectURL(item.preview)
  attachments.value.splice(index, 1)
}

function onDragLeave(event: DragEvent) {
  const container = event.currentTarget as HTMLElement | null
  const next = event.relatedTarget as Node | null
  if (!container || !next || !container.contains(next)) {
    dragDepth.value = 0
  }
}

function onDrop(event: DragEvent) {
  dragDepth.value = 0
  const files = Array.from(event.dataTransfer?.files || [])
  if (files.length) addFiles(files)
}

function onPaste(event: ClipboardEvent) {
  const files = Array.from(event.clipboardData?.files || [])
  if (files.length) {
    event.preventDefault()
    addFiles(files)
  }
}

function sizeText(size: number) {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  if (size >= 1024) return `${Math.round(size / 1024)} KB`
  return `${size} B`
}

/* ---------------- 会话与发送 ---------------- */
async function ensureSession() {
  if (sessionId.value) return sessionId.value
  const res = await createSession({
    title: `体验 · ${agentName.value}`,
    preset_id: agent.value?.preset_id || null
  })
  sessionId.value = res.data.id
  return sessionId.value
}

async function sendPrompt(text: string) {
  if (sending.value) return
  input.value = text
  await nextTick()
  await send()
}

async function send() {
  if (!canSend.value) return
  const text = input.value.trim()
  const files = attachments.value.map((item) => item.file)
  const fileNames = files.map((item) => item.name)
  const userMessage: DisplayMessage = {
    id: renderId('u'),
    role: 'user',
    content: text || '请查看我上传的附件',
    fileNames
  }
  const assistantMessage: DisplayMessage = {
    id: renderId('a'),
    role: 'assistant',
    content: ''
  }
  if (thinkingEnabled.value) {
    assistantMessage.thinking = {
      startedAt: Date.now(),
      doneAt: null,
      expanded: true,
      reasoning: ''
    }
  }

  messages.value.push(userMessage, assistantMessage)
  input.value = ''
  attachments.value.forEach((item) => item.preview && URL.revokeObjectURL(item.preview))
  attachments.value = []
  sendError.value = ''
  sending.value = true
  if (inputRef.value) inputRef.value.style.height = 'auto'
  scrollToBottom()

  try {
    const sid = await ensureSession()
    const images = files.filter((file) => file.type.startsWith('image/'))
    const docs = files.filter((file) => !file.type.startsWith('image/'))
    const res = await createRun(sid, {
      text: text || '请查看我上传的附件',
      images,
      attachments: docs,
      // 将「思考过程」开关真正下发给运行时，模型才会流式返回推理内容
      thinking: thinkingEnabled.value,
      mode: 'agent',
      // 沿用该智能体在「编辑 / 发布」中配置的运行权限，避免体验时被固定为工作区模式
      accessMode: agent.value?.access_mode || 'workspace',
      // 智能体级联网开关：天气、资讯等实时信息依赖它
      webSearch: Boolean(agent.value?.web_search)
    })
    patchMessage(assistantMessage.id, { runId: res.data.run_id })
    pendingRun.value = { runId: res.data.run_id, messageId: assistantMessage.id }
    persistSnapshot()
    openStream(sid, res.data.run_id, assistantMessage.id)
  } catch {
    sending.value = false
    pendingRun.value = null
    sendError.value = '发送失败，请稍后重试。'
    const target = findMessage(assistantMessage.id)
    if (target && !target.content) {
      target.content = '抱歉，本次请求没有成功，请稍后重试。'
    }
    persistSnapshot()
  }
}

function findMessage(id: string) {
  return messages.value.find((item) => item.id === id)
}

function patchMessage(id: string, patch: Partial<DisplayMessage>) {
  const target = findMessage(id)
  if (target) Object.assign(target, patch)
}

function openStream(sid: string, runId: string, messageId: string) {
  closeStream()
  streamFinished = false
  replayReceived = false
  const es = new EventSource(runStreamUrl(sid, runId))
  eventSource = es
  es.onmessage = (event) => {
    let payload: StreamEvent
    try {
      payload = JSON.parse(event.data)
    } catch {
      return
    }
    replayReceived = true
    handleEvent(payload, messageId)
    if (payload.event_type === 'run/end') finishStream()
  }
  es.onerror = () => finishStream()
}

function handleEvent(event: StreamEvent, messageId: string) {
  const type = event.event_type
  const data = (event.payload || {}) as Record<string, any>
  // 必须从响应式数组里取最新代理对象，直接改原始对象不会触发渲染
  const target = findMessage(messageId)
  if (!target) return
  if (type === 'message/reasoning/delta') {
    if (!thinkingEnabled.value || !target.thinking) return
    const delta = data.text ?? data.delta ?? data.content
    if (typeof delta === 'string') {
      target.thinking.reasoning += delta
      followStream()
    }
  } else if (type === 'message/delta') {
    // 首个正式回答增量到达，视为深度思考结束
    completeThinking(target)
    const delta = data.text ?? data.delta ?? data.content
    if (typeof delta === 'string') {
      target.content += delta
      scrollToBottom()
    }
  } else if (type === 'tool/call') {
    if (!target.thinking) return
    const tool = String(data.tool || '工具')
    target.thinking.reasoning += `${target.thinking.reasoning ? '\n' : ''}🔧 调用工具：${tool}`
    followStream()
  } else if (type === 'tool/result') {
    if (!target.thinking) return
    const tool = String(data.tool || '工具')
    target.thinking.reasoning += `\n${data.is_error ? '✗' : '✓'} ${tool} ${data.is_error ? '调用失败' : '返回结果'}`
    followStream()
  } else if (type === 'message/reset') {
    target.content = ''
  } else if (type === 'run/end') {
    // 部分运行时只在结束时回传完整推理：补齐到思考卡片，避免“推理中”结束后内容仍为空
    if (target.thinking && typeof data.reasoning === 'string' && data.reasoning.trim()) {
      if (!target.thinking.reasoning.trim()) {
        target.thinking.reasoning = data.reasoning
      }
    }
    // 保留展开状态，让推理过程结束后仍可直接阅读；用户可手动折叠
    completeThinking(target)
    if (!target.content && typeof data.final_response === 'string') {
      target.content = data.final_response
    }
    scrollToBottom()
  } else if (type === 'run/error') {
    sendError.value = String(data.message || '生成失败，请稍后重试')
  }
}

function finishStream() {
  if (streamFinished) return
  streamFinished = true
  closeStream()
  sending.value = false
  pendingRun.value = null
  const reconnectId = reconnectingMessageId
  reconnectingMessageId = null
  persistSnapshot()
  if (reconnectId && !replayReceived) {
    void hydrateFromServer(reconnectId)
  } else {
    scrollToBottom()
  }
}

function closeStream() {
  if (eventSource) {
    eventSource.close()
    eventSource = null
  }
}

/* ---------------- 思考过程 ---------------- */
function thinkingSeconds(message: DisplayMessage) {
  const thinking = message.thinking
  if (!thinking) return '0.0'
  const end = thinking.doneAt ?? Date.now()
  return Math.max(0, (end - thinking.startedAt) / 1000).toFixed(1)
}

function completeThinking(message: DisplayMessage, collapse = false) {
  const thinking = message.thinking
  if (!thinking) return
  if (!thinking.doneAt) thinking.doneAt = Date.now()
  // 推理结束但回答仍在生成时保持展开，让用户能持续看到推理内容
  if (collapse) thinking.expanded = false
}

function toggleThinking(message: DisplayMessage) {
  if (!message.thinking?.doneAt) return
  message.thinking.expanded = !message.thinking.expanded
}

function openDeepTrace(message: DisplayMessage) {
  deepMessage.value = message
  deepOpen.value = true
}

watch(thinkingEnabled, (value) => {
  try {
    localStorage.setItem(THINKING_KEY, value ? '1' : '0')
  } catch {
    /* localStorage 不可用时仅当前会话生效 */
  }
})

/* ---------------- 消息操作 ---------------- */
async function copyMessage(message: DisplayMessage) {
  try {
    await navigator.clipboard.writeText(message.content)
    ElMessage.success('已复制')
  } catch {
    ElMessage.error('复制失败，请手动选择文本')
  }
}

async function rateMessage(message: DisplayMessage, rating: 1 | -1) {
  if (rating === -1) {
    downTarget = message
    downReasons.value = []
    downNote.value = ''
    downOpen.value = true
    return
  }
  await submitFeedback(message, 1, '')
}

async function submitDownFeedback() {
  if (!downTarget) {
    downOpen.value = false
    return
  }
  feedbackSaving.value = true
  const reason = [...downReasons.value, downNote.value.trim()].filter(Boolean).join('；')
  try {
    await submitFeedback(downTarget, -1, reason)
  } finally {
    feedbackSaving.value = false
    downOpen.value = false
    downTarget = null
  }
}

async function submitFeedback(message: DisplayMessage, rating: 1 | -1, reason: string) {
  message.rating = rating
  const token = agent.value?.widget_token
  if (!token) {
    ElMessage.success(rating === 1 ? '感谢反馈' : '已记录反馈')
    return
  }
  try {
    const res = await fetch(
      `/api/public/agents/${agentId}/feedback?token=${encodeURIComponent(token)}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionId.value || '',
          message_id: message.id,
          rating,
          reason
        })
      }
    )
    if (!res.ok) throw new Error('feedback failed')
    ElMessage.success(rating === 1 ? '感谢反馈' : '已记录反馈')
  } catch {
    ElMessage.error('反馈提交失败，请稍后重试')
  }
}

async function openTrace(message: DisplayMessage) {
  if (!message.runId) return
  traceOpen.value = true
  traceLoading.value = true
  traceError.value = ''
  traceData.value = null
  try {
    const res = await getRunTrajectory(message.runId)
    traceData.value = res.data
  } catch {
    traceError.value = '执行轨迹加载失败，请稍后重试'
  } finally {
    traceLoading.value = false
  }
}

function durationText(ms?: number) {
  const value = Number(ms || 0)
  if (value >= 60000) return `${(value / 60000).toFixed(1)} 分钟`
  if (value >= 1000) return `${(value / 1000).toFixed(1)} 秒`
  return `${value} 毫秒`
}

async function clearConversation() {
  const sid = sessionId.value
  closeStream()
  sending.value = false
  pendingRun.value = null
  messages.value = []
  sessionId.value = null
  try {
    sessionStorage.removeItem(storageKey)
  } catch {
    /* 存储不可用时忽略 */
  }
  input.value = ''
  sendError.value = ''
  deepOpen.value = false
  deepMessage.value = null
  attachments.value.forEach((item) => item.preview && URL.revokeObjectURL(item.preview))
  attachments.value = []
  if (sid) {
    try {
      await deleteSession(sid)
    } catch {
      /* 本地已清空，服务端清理失败不阻塞 */
    }
  }
  ElMessage.success('已清除当前对话')
}

watch([sessionId, messages, pendingRun], schedulePersist, { deep: true })

onMounted(() => {
  restoreSnapshot()
  window.addEventListener('beforeunload', persistSnapshot)
  void loadAgent()
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', persistSnapshot)
  persistSnapshot()
  closeStream()
})
</script>

<style scoped lang="scss">
.xp-page {
  position: relative;
  display: flex;
  flex-direction: column;
  height: calc(100vh - 112px);
  min-height: 560px;
  overflow: hidden;
  background:
    radial-gradient(900px 420px at 12% -10%, rgb(59 130 246 / 10%), transparent 62%),
    radial-gradient(760px 380px at 92% 0%, rgb(124 58 237 / 9%), transparent 60%),
    var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 20px;
}

.xp-aura {
  position: absolute;
  border-radius: 50%;
  pointer-events: none;
  filter: blur(70px);
  opacity: 0.55;

  &--a {
    top: -120px;
    left: 8%;
    width: 320px;
    height: 320px;
    background: rgb(59 130 246 / 18%);
  }

  &--b {
    right: 4%;
    bottom: -140px;
    width: 360px;
    height: 360px;
    background: rgb(124 58 237 / 14%);
  }
}

/* ---------------- 顶部 ---------------- */
.xp-head {
  position: relative;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  background: color-mix(in srgb, var(--app-surface) 72%, transparent);
  border-bottom: 1px solid var(--app-border);
  backdrop-filter: blur(10px);
}

.head-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.back-btn {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 4px;
  height: 30px;
  padding: 0 10px;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 8px;
  transition: all 0.16s;

  &:hover {
    color: #2563eb;
    background: rgb(59 130 246 / 8%);
    border-color: rgb(59 130 246 / 18%);
  }
}

.head-divider {
  width: 1px;
  height: 20px;
  background: var(--app-border);
}

.head-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  overflow: hidden;
  font-size: 18px;
  background: linear-gradient(135deg, rgb(59 130 246 / 16%), rgb(124 58 237 / 14%));
  border: 1px solid var(--app-border);
  border-radius: 10px;

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
}

.head-meta {
  min-width: 0;

  strong {
    display: block;
    overflow: hidden;
    font-size: 13.5px;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    display: block;
    margin-top: 1px;
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.head-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 10px;
}

.think-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: var(--app-text-2);
  cursor: pointer;
  user-select: none;

  span {
    white-space: nowrap;
  }
}

.clear-btn {
  width: 34px;
  height: 34px;
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 10px;
  transition: all 0.16s;

  &:hover:not(:disabled) {
    background: rgb(59 130 246 / 8%);
    border-color: rgb(59 130 246 / 30%);
    transform: translateY(-1px);
  }

  &:disabled {
    cursor: default;
    opacity: 0.4;
  }
}

/* ---------------- 主体 ---------------- */
.xp-main {
  position: relative;
  z-index: 1;
  flex: 1;
  padding: 24px 10px 14px;
  overflow-y: auto;
  /* 隐藏占位滚动条，避免消息区右侧被压缩、与输入框产生横向错位 */
  scrollbar-width: none;

  &::-webkit-scrollbar {
    width: 0;
    height: 0;
  }
}

.xp-state {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  height: 100%;
  font-size: 13px;
  color: var(--app-text-3);

  &.error {
    color: #dc2626;
  }
}

/* 空状态 */
.xp-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 100%;
  padding: 10px 16px 30px;
  text-align: center;

  h1 {
    margin: 26px 0 8px;
    font-size: clamp(18px, 2.2vw, 24px);
    font-weight: 800;
    color: var(--app-text-1);
  }
}

.orb-stage {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 156px;
  height: 156px;
}

.orb-halo {
  position: absolute;
  inset: 8px;
  background: radial-gradient(circle, rgb(59 130 246 / 32%), rgb(124 58 237 / 12%) 55%, transparent 72%);
  border-radius: 50%;
  animation: breathe 4s ease-in-out infinite;
}

.orb-ring {
  position: absolute;
  inset: 18px;
  border: 1px dashed rgb(59 130 246 / 26%);
  border-radius: 50%;
  animation: orbit 26s linear infinite;
}

.orb {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 96px;
  height: 96px;
  overflow: hidden;
  font-size: 44px;
  background:
    linear-gradient(145deg, rgb(255 255 255 / 92%), rgb(241 245 255 / 76%));
  border: 1px solid rgb(255 255 255 / 70%);
  border-radius: 28px;
  box-shadow:
    0 18px 44px rgb(59 130 246 / 22%),
    0 2px 10px rgb(15 23 42 / 6%),
    inset 0 1px 0 rgb(255 255 255 / 90%);
  animation: float 5s ease-in-out infinite;

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
}

html.dark .orb {
  background: linear-gradient(145deg, #1e293b, #0f172a);
  border-color: rgb(148 163 184 / 20%);
  box-shadow: 0 18px 44px rgb(2 6 23 / 55%);
}

.welcome-sub {
  max-width: 560px;
  margin: 0 0 26px;
  font-size: 13px;
  line-height: 1.8;
  color: var(--app-text-3);
}

.quick-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  justify-content: center;
}

.quick-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 15px;
  font-size: 12.5px;
  color: var(--app-text-2);
  cursor: pointer;
  background: color-mix(in srgb, var(--app-surface) 82%, transparent);
  border: 1px solid var(--app-border);
  border-radius: 999px;
  transition: all 0.18s;

  &:hover:not(:disabled) {
    color: #2563eb;
    background: rgb(59 130 246 / 8%);
    border-color: rgb(59 130 246 / 32%);
    transform: translateY(-1px);
    box-shadow: 0 8px 18px rgb(59 130 246 / 12%);
  }

  &:disabled {
    cursor: default;
    opacity: 0.5;
  }
}

/* 消息 */
.msg-list {
  display: flex;
  flex-direction: column;
  gap: 24px;
  /* 对话占满内容区：助手贴左、用户贴右，避免两侧出现大面积留白 */
  max-width: none;
  margin: 0;
  padding: 4px 0 22px;
}

.msg-row {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  animation: rise 0.3s ease both;

  &.user {
    justify-content: flex-end;
  }
}

.mini-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  margin-top: 2px;
  overflow: hidden;
  font-size: 17px;
  background: linear-gradient(160deg, var(--app-surface), var(--app-surface-soft));
  border: 1px solid var(--app-border);
  border-radius: 11px;
  box-shadow: 0 4px 12px rgb(15 23 42 / 6%);

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  &.user {
    font-size: 12px;
    font-weight: 700;
    color: #fff;
    background: linear-gradient(135deg, #3b82f6, #7c3aed);
    border: none;
    box-shadow: 0 6px 16px rgb(79 70 229 / 28%);
  }
}

.msg-body {
  min-width: 0;
  max-width: min(78%, 920px);
}

/* 助手侧占满可用宽度，推理面板与回答排版更舒展 */
.msg-row.assistant .msg-body {
  flex: 1 1 auto;
}

.msg-row.user .msg-body {
  max-width: min(68%, 680px);
}

.bubble {
  padding: 6px 2px;
  font-size: 13.5px;
  line-height: 1.78;
  border-radius: 18px;
}

/* 对话气泡与页面背景融合，只保留文字与左侧头像作为区分 */
.bubble.user {
  color: var(--app-text-1);
  background: transparent;
  border: none;
  box-shadow: none;
}

.user-text {
  color: var(--app-text-1);
  white-space: pre-wrap;
}

.bubble-files {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;

  span {
    padding: 3px 8px;
    font-size: 11px;
    color: var(--app-text-2);
    background: color-mix(in srgb, var(--app-surface) 72%, transparent);
    border: 1px solid var(--app-border);
    border-radius: 6px;
  }
}

.bubble.user .bubble-files span {
  color: var(--app-text-2);
  background: transparent;
  border-color: var(--app-border);
}

.bubble.ai {
  background: transparent;
  border: none;
  box-shadow: none;
}

html.dark .think-title {
  color: #a5b4fc;
}

/* 思考过程卡片 */
.think-card {
  width: 100%;
  margin-bottom: 10px;
  overflow: hidden;
  background-color: var(--app-surface);
  background-image: linear-gradient(135deg, rgb(59 130 246 / 7%), rgb(124 58 237 / 6%));
  border: 1px solid rgb(99 102 241 / 16%);
  border-radius: 14px;
  box-shadow: 0 6px 18px rgb(59 130 246 / 6%);
}

.think-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  padding: 10px 13px;
  font-size: 12px;
  color: var(--app-text-2);
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: none;
  transition: background-color 0.16s ease;

  &:hover:not(:disabled) {
    background: rgb(99 102 241 / 7%);
  }

  &:disabled {
    cursor: default;
  }
}

.think-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: #4338ca;
}

.think-chevron {
  flex-shrink: 0;
  font-size: 12px;
  transition: transform 0.22s ease;

  &.open {
    transform: rotate(180deg);
  }
}

.think-body {
  max-height: 220px;
  padding: 0 12px 10px;
  overflow-y: auto;
  font-size: 12px;
  line-height: 1.75;
  color: var(--app-text-2);
  border-top: 1px dashed var(--app-border);

  p {
    margin: 8px 0 0;
    white-space: pre-wrap;
  }
}

.think-loading {
  color: var(--app-text-3);
  animation: think-pulse 1.4s ease-in-out infinite;
}

@keyframes think-pulse {
  0%,
  100% {
    opacity: 0.6;
  }

  50% {
    opacity: 1;
  }
}

.cot-trace-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  margin-top: 7px;
  font-size: 11.5px;
  color: #2563eb;
  cursor: pointer;
  background: transparent;
  border: none;

  &:hover {
    text-decoration: underline;
  }
}

.caret {
  display: inline-block;
  width: 7px;
  height: 15px;
  margin-left: 3px;
  vertical-align: -2px;
  background: #2563eb;
  border-radius: 2px;
  animation: blink 1s steps(2, start) infinite;
}

/* AI 操作栏 */
.ai-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 6px;
  opacity: 0;
  transition: opacity 0.16s;

  button {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 26px;
    padding: 0 8px;
    font-size: 11.5px;
    color: var(--app-text-3);
    cursor: pointer;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    transition: all 0.14s;

    &:hover:not(:disabled) {
      color: #2563eb;
      background: rgb(59 130 246 / 8%);
      border-color: rgb(59 130 246 / 18%);
    }

    &.active {
      color: #2563eb;
      background: rgb(59 130 246 / 12%);
      border-color: rgb(59 130 246 / 30%);
    }

    &:disabled {
      cursor: default;
      opacity: 0.4;
    }
  }
}

.msg-row:hover .ai-actions,
.ai-actions:focus-within {
  opacity: 1;
}

@media (hover: none) {
  .ai-actions {
    opacity: 1;
  }
}

.send-error {
  align-self: center;
  padding: 6px 12px;
  font-size: 12px;
  color: #dc2626;
  background: rgb(239 68 68 / 8%);
  border-radius: 8px;
}

/* ---------------- 输入区 ---------------- */
.xp-composer {
  position: relative;
  z-index: 2;
  /* 与消息区左右边缘保持一致（xp-main 10px + msg-list 0） */
  padding: 12px 10px 14px;
  background: color-mix(in srgb, var(--app-surface) 78%, transparent);
  border-top: 1px solid var(--app-border);
  backdrop-filter: blur(12px);
}

.composer-inner {
  position: relative;
  max-width: none;
  margin: 0;
}

.drop-mask {
  position: absolute;
  inset: -8px;
  z-index: 5;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 600;
  color: #2563eb;
  background: rgb(59 130 246 / 9%);
  border: 2px dashed rgb(59 130 246 / 45%);
  border-radius: 14px;
}

.file-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.file-card {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 260px;
  padding: 6px 8px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 10px;
  box-shadow: 0 4px 12px rgb(15 23 42 / 4%);

  img {
    width: 34px;
    height: 34px;
    object-fit: cover;
    border-radius: 7px;
  }
}

.file-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  font-size: 16px;
  background: var(--app-surface-soft);
  border-radius: 7px;
}

.file-meta {
  min-width: 0;

  strong {
    display: block;
    overflow: hidden;
    font-size: 11.5px;
    font-weight: 600;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    font-size: 10px;
    color: var(--app-text-3);
  }
}

.file-del {
  flex-shrink: 0;
  padding: 0 2px;
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
  background: transparent;
  border: none;
  opacity: 0.65;
  transition: opacity 0.14s;

  &:hover {
    opacity: 1;
  }
}

.input-row {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 12px 14px 12px 18px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 18px;
  box-shadow: 0 12px 30px rgb(15 23 42 / 6%);
  transition: border-color 0.16s, box-shadow 0.16s;

  &:focus-within {
    border-color: rgb(59 130 246 / 42%);
    box-shadow:
      0 0 0 3px rgb(59 130 246 / 10%),
      0 14px 32px rgb(59 130 246 / 10%);
  }

  textarea {
    flex: 1;
    min-height: 46px;
    max-height: 180px;
    padding: 8px 0;
    overflow-y: auto;
    font-family: inherit;
    font-size: 14px;
    line-height: 1.7;
    color: var(--app-text-1);
    resize: none;
    background: transparent;
    border: none;
    outline: none;

    &::placeholder {
      color: var(--app-text-3);
    }
  }
}

.send-btn {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  font-size: 18px;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(135deg, #3b82f6, #6d5efc);
  border: none;
  border-radius: 12px;
  box-shadow: 0 8px 20px rgb(59 130 246 / 30%);
  transition: all 0.16s;

  &:hover:not(:disabled) {
    transform: translateY(-1px);
    box-shadow: 0 10px 22px rgb(59 130 246 / 36%);
  }

  &:disabled {
    cursor: default;
    box-shadow: none;
    opacity: 0.38;
  }
}

.composer-hint {
  margin: 7px 2px 0;
  font-size: 10.5px;
  color: var(--app-text-3);
}

/* ---------------- Markdown ---------------- */
.md-body {
  color: var(--app-text-1);

  :deep(p) {
    margin: 0 0 8px;

    &:last-child {
      margin-bottom: 0;
    }
  }

  :deep(h1),
  :deep(h2),
  :deep(h3),
  :deep(h4) {
    margin: 14px 0 8px;
    font-weight: 700;
    line-height: 1.4;
  }

  :deep(h1) { font-size: 19px; }
  :deep(h2) { font-size: 17px; }
  :deep(h3) { font-size: 15px; }

  :deep(ul),
  :deep(ol) {
    padding-left: 20px;
    margin: 6px 0 10px;
  }

  :deep(li) {
    margin: 3px 0;
  }

  :deep(code) {
    padding: 1px 5px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px;
    color: #db2777;
    background: rgb(15 23 42 / 5%);
    border-radius: 5px;
  }

  :deep(pre) {
    padding: 12px 14px;
    margin: 10px 0;
    overflow-x: auto;
    background: #0f172a;
    border-radius: 10px;

    code {
      padding: 0;
      color: #e2e8f0;
      background: transparent;
    }
  }

  :deep(blockquote) {
    padding: 4px 12px;
    margin: 8px 0;
    color: var(--app-text-2);
    border-left: 3px solid rgb(59 130 246 / 35%);
  }

  :deep(table) {
    width: 100%;
    margin: 10px 0;
    font-size: 12px;
    border-collapse: collapse;

    th,
    td {
      padding: 6px 10px;
      border: 1px solid var(--app-border);
    }

    th {
      background: var(--app-surface-soft);
    }
  }

  :deep(a) {
    color: #2563eb;
    text-decoration: none;

    &:hover {
      text-decoration: underline;
    }
  }

  :deep(img) {
    max-width: 100%;
    border-radius: 8px;
  }
}

/* ---------------- 轨迹抽屉 ---------------- */
.trace-state {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 60px 20px;
  font-size: 13px;
  color: var(--app-text-3);

  &.error {
    color: #dc2626;
  }
}

.trace-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 18px;

  > div {
    padding: 10px 12px;
    background: var(--app-surface-soft);
    border: 1px solid var(--app-border);
    border-radius: 10px;
  }

  span {
    display: block;
    font-size: 10.5px;
    color: var(--app-text-3);
  }

  strong {
    display: block;
    margin-top: 3px;
    font-size: 14px;
    color: var(--app-text-1);
  }
}

.trace-round {
  padding: 12px 0 4px;
  border-top: 1px dashed var(--app-border);
}

.round-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;

  b {
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.trace-step {
  display: flex;
  gap: 10px;
  padding: 6px 0;
}

.step-dot {
  flex-shrink: 0;
  width: 8px;
  height: 8px;
  margin-top: 6px;
  background: #94a3b8;
  border-radius: 50%;

  &.completed,
  &.done,
  &.ok {
    background: #10b981;
  }

  &.error,
  &.failed {
    background: #ef4444;
  }

  &.running {
    background: #3b82f6;
    box-shadow: 0 0 0 3px rgb(59 130 246 / 18%);
  }
}

.step-main {
  flex: 1;
  min-width: 0;
}

.step-title {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;

  strong {
    font-size: 12px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  small {
    flex-shrink: 0;
    font-size: 10px;
    color: var(--app-text-3);
  }
}

.step-content {
  max-height: 160px;
  padding: 8px 10px;
  margin: 6px 0 2px;
  overflow: auto;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  line-height: 1.6;
  color: var(--app-text-2);
  white-space: pre-wrap;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 8px;
}

/* 深度思考轨迹 */
.cot-summary {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 12px 14px;
  margin-bottom: 18px;
  background: linear-gradient(135deg, rgb(59 130 246 / 9%), rgb(124 58 237 / 7%));
  border: 1px solid var(--app-border);
  border-radius: 12px;

  .cot-summary-icon {
    font-size: 22px;
  }

  strong {
    display: block;
    font-size: 13px;
    color: var(--app-text-1);
  }

  small {
    display: block;
    margin-top: 2px;
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.cot-timeline {
  padding: 0;
  margin: 0;
  list-style: none;
}

.cot-step {
  position: relative;
  display: flex;
  gap: 12px;
  padding-bottom: 20px;
}

.cot-line {
  position: absolute;
  top: 14px;
  bottom: 0;
  left: 5px;
  width: 2px;
  background: linear-gradient(var(--app-border), transparent);
}

.cot-dot {
  position: relative;
  z-index: 1;
  flex-shrink: 0;
  width: 12px;
  height: 12px;
  margin-top: 3px;
  background: #10b981;
  border-radius: 50%;
  box-shadow: 0 0 0 3px rgb(16 185 129 / 14%);

  &.current {
    background: #3b82f6;
    box-shadow: 0 0 0 3px rgb(59 130 246 / 16%);
  }
}

.cot-step-main {
  flex: 1;
  min-width: 0;
}

.cot-step-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;

  strong {
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    flex-shrink: 0;
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.cot-step-main p {
  margin: 3px 0 0;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--app-text-3);
}

.cot-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;

  span {
    padding: 2px 7px;
    font-size: 10px;
    color: var(--app-text-2);
    background: var(--app-surface-soft);
    border: 1px solid var(--app-border);
    border-radius: 999px;
  }
}

.cot-note {
  margin-top: 12px;
  font-size: 10.5px;
  line-height: 1.7;
  color: var(--app-text-3);
}

.down-tip {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--app-text-3);
}

.down-group {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin-bottom: 12px;
}

/* ---------------- 动效 ---------------- */
@keyframes breathe {
  0%, 100% { opacity: 0.55; transform: scale(0.94); }
  50% { opacity: 1; transform: scale(1.08); }
}

@keyframes orbit {
  to { transform: rotate(360deg); }
}

@keyframes float {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-5px); }
}

@keyframes blink {
  50% { opacity: 0; }
}

@keyframes rise {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: translateY(0); }
}

.spin {
  animation: orbit 0.9s linear infinite;
}

/* ---------------- 响应式 ---------------- */
@media (max-width: 760px) {
  .xp-page {
    height: calc(100vh - 96px);
    border-radius: 14px;
  }

  .xp-head {
    padding: 10px 14px;
  }

  .back-btn {
    padding: 0 6px;
  }

  .back-text {
    display: none;
  }

  .head-divider {
    display: none;
  }

  .xp-main {
    padding: 18px 14px 8px;
  }

  .msg-list {
    padding: 4px 0 18px;
  }

  .msg-body {
    max-width: 86%;
  }

  .msg-row.user .msg-body {
    max-width: 84%;
  }

  .composer-inner {
    max-width: 100%;
  }

  .bubble {
    padding: 10px 13px;
    font-size: 13px;
  }

  .xp-composer {
    padding: 10px 14px 12px;
  }

  .composer-hint {
    display: none;
  }

  .trace-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 520px) {
  .think-toggle span {
    display: none;
  }
}

@media (max-width: 420px) {
  .xp-empty h1 {
    font-size: 17px;
  }

  .quick-chip {
    height: 32px;
    padding: 0 12px;
    font-size: 12px;
  }

  .orb-stage {
    width: 132px;
    height: 132px;
  }

  .orb {
    width: 82px;
    height: 82px;
    font-size: 38px;
    border-radius: 22px;
  }
}
</style>
