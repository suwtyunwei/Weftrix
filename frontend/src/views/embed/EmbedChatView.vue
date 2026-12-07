<template>
  <div
    class="widget-root"
    :class="{
      preview,
      open,
      dark: previewTheme === 'dark',
      left: appearance.position === 'bottom-left'
    }"
    :style="{ '--w-primary': appearance.theme_color || '#3b82f6' }"
  >
    <transition name="panel">
      <section v-if="open" class="widget-panel" :class="{ embedded: preview }">
        <header class="panel-head">
          <span class="panel-avatar">
            <img v-if="appearance.avatar" :src="appearance.avatar" alt="" />
            <span v-else>{{ appearance.icon || '🤖' }}</span>
          </span>
          <div class="panel-title">
            <strong>{{ displayName }}</strong>
            <small>
              <i class="online-dot" />
              {{ appearance.subtitle || 'AI 智能助手' }}
            </small>
          </div>
          <button v-if="!preview" type="button" class="panel-close" aria-label="收起" @click="setOpen(false)">
            <svg viewBox="0 0 24 24" width="15" height="15">
              <path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" />
            </svg>
          </button>
        </header>

        <div ref="listRef" class="panel-body">
          <div v-if="loadError" class="state-box state-box--error">
            <strong>助手加载失败</strong>
            <span>{{ loadError }}</span>
          </div>

          <template v-else>
            <div v-if="!messages.length" class="msg assistant">
              <div class="avatar-mini">{{ appearance.icon || '🤖' }}</div>
              <div class="bubble" v-html="welcomeHtml" />
            </div>
            <div
              v-for="(item, index) in messages"
              :key="index"
              class="msg"
              :class="item.role"
            >
              <div v-if="item.role === 'assistant'" class="avatar-mini">
                {{ appearance.icon || '🤖' }}
              </div>
              <div v-if="item.role === 'user'" class="bubble plain">{{ item.content }}</div>
              <div v-else class="msg-main">
                <div
                  class="bubble md"
                  :class="{ typing: sending && index === messages.length - 1 }"
                  v-html="renderMarkdown(item.content)"
                />
                <div
                  v-if="item.content && !(sending && index === messages.length - 1)"
                  class="feedback-row"
                >
                  <button
                    type="button"
                    class="feedback-btn"
                    :class="{ active: item.rating === 1 }"
                    aria-label="回答有帮助"
                    @click="sendFeedback(item, 1)"
                  >
                    👍
                  </button>
                  <button
                    type="button"
                    class="feedback-btn"
                    :class="{ active: item.rating === -1 }"
                    aria-label="回答没帮助"
                    @click="sendFeedback(item, -1)"
                  >
                    👎
                  </button>
                  <small v-if="item.rating">已反馈，感谢</small>
                </div>
              </div>
            </div>

            <div v-if="errorText" class="state-box state-box--error">
              <span>{{ errorText }}</span>
            </div>
          </template>
        </div>

        <footer class="panel-foot">
          <textarea
            v-model="input"
            rows="1"
            :placeholder="sending ? '正在回复…' : '输入消息，Enter 发送'"
            :disabled="sending || !!loadError"
            @keydown.enter.exact.prevent="send"
          />
          <button
            type="button"
            class="send-btn"
            :disabled="!input.trim() || sending || !!loadError"
            @click="send"
          >
            <svg viewBox="0 0 24 24" width="17" height="17">
              <path d="M3.4 20.4l17.4-8.4L3.4 3.6 3.4 10l12 2-12 2z" fill="currentColor" />
            </svg>
          </button>
        </footer>
      </section>
    </transition>

    <transition name="bubble">
      <button
        v-if="!open"
        type="button"
        class="widget-bubble"
        :aria-label="displayName"
        @click="setOpen(true)"
      >
        <img v-if="appearance.avatar" :src="appearance.avatar" alt="" />
        <span v-else>{{ appearance.icon || '🤖' }}</span>
        <i class="bubble-pulse" />
      </button>
    </transition>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import MarkdownIt from 'markdown-it'

interface Appearance {
  assistant_name: string
  subtitle: string
  welcome: string
  theme_color: string
  avatar: string
  icon: string
  position: 'bottom-right' | 'bottom-left'
  width: number
  height: number
}

interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  /** 用于绑定满意度反馈 */
  id?: string
  rating?: 1 | -1
}

const params = new URLSearchParams(window.location.search)
const agentId = params.get('agent') || ''
const token = params.get('token') || ''
const parentOrigin = params.get('host') || ''
const preview = params.get('preview') === '1'
const previewTheme = ref<'light' | 'dark'>(
  params.get('theme') === 'dark' ? 'dark' : 'light'
)
const userId = params.get('user_id') || ''
const userName = params.get('user_name') || ''

const md = new MarkdownIt({ html: false, breaks: true, linkify: true })

const appearance = reactive<Appearance>({
  assistant_name: '',
  subtitle: 'AI 智能助手',
  welcome: '你好，我是你的专属智能助手，有什么可以帮你？',
  theme_color: params.get('color') || '#3b82f6',
  avatar: '',
  icon: '🤖',
  position: params.get('position') === 'bottom-left' ? 'bottom-left' : 'bottom-right',
  width: 384,
  height: 600
})

const configName = ref('')
const open = ref(preview)
const messages = ref<ChatMessage[]>([])
const input = ref('')
const sending = ref(false)
const sessionId = ref<string | null>(null)
const errorText = ref('')
const loadError = ref('')
const listRef = ref<HTMLElement | null>(null)

const displayName = computed(
  () => appearance.assistant_name || configName.value || 'AI 助手'
)
const welcomeHtml = computed(() =>
  renderMarkdown(appearance.welcome || '你好，我是你的专属智能助手，有什么可以帮你？')
)

function renderMarkdown(text: string) {
  return md.render(text || '')
}

function scrollToBottom() {
  nextTick(() => {
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  })
}

watch(
  () => [messages.value.length, messages.value[messages.value.length - 1]?.content],
  scrollToBottom
)

function setOpen(value: boolean) {
  open.value = value
  if (!preview) {
    window.parent?.postMessage(
      {
        type: 'weftrix-widget-state',
        open: value,
        width: appearance.width,
        height: appearance.height
      },
      '*'
    )
  }
  if (value) scrollToBottom()
}

function apiUrl(path: string) {
  const query = new URLSearchParams({ token })
  if (parentOrigin) query.set('origin', parentOrigin)
  return `${path}?${query.toString()}`
}

async function loadConfig() {
  if (!agentId || !token) {
    loadError.value = '缺少智能体参数，请重新生成嵌入代码'
    return
  }
  try {
    const res = await fetch(apiUrl(`/api/public/agents/${agentId}/config`))
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}))
      throw new Error(detail.detail || `HTTP ${res.status}`)
    }
    const data = await res.json()
    configName.value = data.name || ''
    Object.assign(appearance, data.appearance || {})
    if (params.get('position')) {
      appearance.position =
        params.get('position') === 'bottom-left' ? 'bottom-left' : 'bottom-right'
    }
    if (preview) {
      window.parent?.postMessage({ type: 'weftrix-widget-ready' }, '*')
    }
  } catch (err) {
    loadError.value = (err as Error).message || '请检查凭证或域名白名单'
  }
}

async function send() {
  const text = input.value.trim()
  if (!text || sending.value) return
  input.value = ''
  errorText.value = ''
  messages.value.push({ role: 'user', content: text })
  const assistantIndex = messages.value.length
  messages.value.push({
    role: 'assistant',
    content: '',
    id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  })
  // 数组是深度响应式，取到的是代理对象，流式追加可实时触发视图更新
  const assistant = messages.value[assistantIndex]
  sending.value = true
  scrollToBottom()

  try {
    const res = await fetch(apiUrl(`/api/public/agents/${agentId}/chat`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: text,
        session_id: sessionId.value,
        stream: true,
        user_id: userId || null,
        user_name: userName || null
      })
    })
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}))
      throw new Error(detail.detail || `HTTP ${res.status}`)
    }
    if (!res.body) throw new Error('当前浏览器不支持流式响应')

    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() || ''
      for (const block of blocks) {
        const lines = block.split('\n')
        const eventLine = lines.find((line) => line.startsWith('event: '))
        const dataLine = lines.find((line) => line.startsWith('data: '))
        if (!dataLine) continue
        let data: Record<string, unknown>
        try {
          data = JSON.parse(dataLine.slice(6))
        } catch {
          continue
        }
        const event = eventLine ? eventLine.slice(7).trim() : 'message'
        if (event === 'delta') {
          assistant.content += String(data.text || '')
        } else if (event === 'done') {
          sessionId.value = String(data.session_id || sessionId.value || '')
          if (!assistant.content) {
            assistant.content = String(data.content || '')
          }
        } else if (event === 'error') {
          errorText.value = String(data.message || '助手暂时无法回复')
          if (!assistant.content) {
            messages.value.splice(assistantIndex, 1)
          }
        }
      }
    }
    if (!assistant.content && !errorText.value) {
      assistant.content = '（未收到回复，请稍后重试）'
    }
  } catch (err) {
    errorText.value = (err as Error).message || '发送失败，请稍后重试'
    if (assistantIndex < messages.value.length) {
      messages.value.splice(assistantIndex, 1)
    }
  } finally {
    sending.value = false
    scrollToBottom()
  }
}

async function sendFeedback(item: ChatMessage, rating: 1 | -1) {
  if (!sessionId.value) return
  try {
    const res = await fetch(apiUrl(`/api/public/agents/${agentId}/feedback`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId.value,
        message_id: item.id || '',
        rating
      })
    })
    if (!res.ok) throw new Error('feedback failed')
    item.rating = rating
  } catch {
    errorText.value = '反馈提交失败，请稍后重试'
  }
}

function onMessage(event: MessageEvent) {
  const data = event.data
  if (!data) return
  if (data.type === 'weftrix-widget-toggle') {
    setOpen(!!data.open)
    return
  }
  if (data.type !== 'weftrix-preview-config') return
  const config = data.config || {}
  if (config.theme === 'dark' || config.theme === 'light') {
    previewTheme.value = config.theme
  }
  Object.assign(appearance, {
    ...appearance,
    ...config,
    assistant_name: config.assistant_name || config.name || appearance.assistant_name
  })
}

onMounted(() => {
  document.documentElement.style.background = 'transparent'
  document.body.style.background = 'transparent'
  document.body.style.margin = '0'
  window.addEventListener('message', onMessage)
  void loadConfig()
  if (!preview) {
    window.parent?.postMessage(
      {
        type: 'weftrix-widget-state',
        open: false,
        width: appearance.width,
        height: appearance.height
      },
      '*'
    )
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('message', onMessage)
})
</script>

<style scoped lang="scss">
.widget-root {
  position: relative;
  width: 100%;
  height: 100%;
  font-family:
    'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei',
    sans-serif;

  &.preview {
    display: flex;
    align-items: flex-end;
    justify-content: center;
    padding: 16px;
  }
}

.widget-bubble {
  position: absolute;
  right: 12px;
  bottom: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 58px;
  height: 58px;
  font-size: 27px;
  cursor: pointer;
  background: linear-gradient(135deg, var(--w-primary), color-mix(in srgb, var(--w-primary) 70%, #111));
  border: none;
  border-radius: 50%;
  box-shadow: 0 12px 30px color-mix(in srgb, var(--w-primary) 38%, transparent);
  transition: transform 0.18s ease, box-shadow 0.18s ease;

  .left & {
    right: auto;
    left: 12px;
  }

  &:hover {
    box-shadow: 0 16px 36px color-mix(in srgb, var(--w-primary) 48%, transparent);
    transform: translateY(-2px);
  }

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    border-radius: 50%;
  }

  span {
    line-height: 1;
  }
}

.bubble-pulse {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 10px;
  height: 10px;
  background: #22c55e;
  border: 2px solid #fff;
  border-radius: 50%;
}

.widget-panel {
  display: flex;
  flex-direction: column;
  width: min(100vw, 384px);
  height: min(100vh, 600px);
  overflow: hidden;
  background: #fff;
  border-radius: 18px;
  box-shadow: 0 24px 60px rgb(15 23 42 / 22%);

  &.embedded {
    width: 100%;
    max-width: 400px;
    height: 100%;
    max-height: 620px;
    border: 1px solid rgb(15 23 42 / 8%);
    border-radius: 16px;
    box-shadow: 0 18px 44px rgb(15 23 42 / 16%);
  }
}

.panel-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  color: #fff;
  background:
    radial-gradient(200px 80px at 100% 0%, rgb(255 255 255 / 22%), transparent 70%),
    linear-gradient(135deg, var(--w-primary), color-mix(in srgb, var(--w-primary) 65%, #111));
}

.panel-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  overflow: hidden;
  font-size: 18px;
  background: rgb(255 255 255 / 22%);
  border: 1px solid rgb(255 255 255 / 30%);
  border-radius: 10px;

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
}

.panel-title {
  flex: 1;
  min-width: 0;

  strong {
    display: block;
    overflow: hidden;
    font-size: 13.5px;
    font-weight: 700;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    display: flex;
    align-items: center;
    gap: 5px;
    margin-top: 1px;
    font-size: 10.5px;
    opacity: 0.85;
  }
}

.online-dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  background: #4ade80;
  border-radius: 50%;
}

.panel-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  color: #fff;
  cursor: pointer;
  background: rgb(255 255 255 / 14%);
  border: none;
  border-radius: 7px;

  &:hover {
    background: rgb(255 255 255 / 24%);
  }
}

.panel-body {
  flex: 1;
  min-height: 0;
  padding: 14px 12px;
  overflow-y: auto;
  background:
    linear-gradient(180deg, color-mix(in srgb, var(--w-primary) 4%, #f8fafc), #f8fafc 120px);
}

.msg {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 12px;

  &.user {
    flex-direction: row-reverse;
  }
}

.avatar-mini {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  font-size: 14px;
  background: #fff;
  border: 1px solid rgb(15 23 42 / 8%);
  border-radius: 8px;
}

.bubble {
  max-width: 78%;
  padding: 9px 12px;
  font-size: 12.5px;
  line-height: 1.65;
  color: #1f2937;
  word-break: break-word;
  background: #fff;
  border: 1px solid rgb(15 23 42 / 6%);
  border-radius: 4px 12px 12px;
  box-shadow: 0 2px 6px rgb(15 23 42 / 4%);

  &.plain {
    color: #fff;
    white-space: pre-wrap;
    background: linear-gradient(135deg, var(--w-primary), color-mix(in srgb, var(--w-primary) 78%, #111));
    border: none;
    border-radius: 12px 4px 12px 12px;
  }

  &.md {
    :deep(p) {
      margin: 0 0 6px;

      &:last-child {
        margin-bottom: 0;
      }
    }

    :deep(ul),
    :deep(ol) {
      padding-left: 18px;
      margin: 4px 0;
    }

    :deep(code) {
      padding: 1px 4px;
      font-family: Consolas, monospace;
      font-size: 11.5px;
      background: rgb(15 23 42 / 6%);
      border-radius: 4px;
    }

    :deep(pre) {
      padding: 8px 10px;
      margin: 6px 0;
      overflow-x: auto;
      background: #0f172a;
      border-radius: 8px;

      code {
        padding: 0;
        color: #e2e8f0;
        background: transparent;
      }
    }
  }

  &.typing::after {
    display: inline-block;
    width: 6px;
    height: 13px;
    vertical-align: text-bottom;
    content: '';
    background: var(--w-primary);
    border-radius: 1px;
    animation: blink 1s steps(2) infinite;
  }
}

@keyframes blink {
  50% { opacity: 0; }
}

.state-box {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  margin-bottom: 12px;
  font-size: 11.5px;
  line-height: 1.6;
  border-radius: 9px;

  &--error {
    color: #b91c1c;
    background: rgb(239 68 68 / 8%);
    border: 1px solid rgb(239 68 68 / 18%);
  }

  strong {
    font-size: 12px;
  }
}

.panel-foot {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 10px 12px 12px;
  background: #fff;
  border-top: 1px solid rgb(15 23 42 / 6%);

  textarea {
    flex: 1;
    max-height: 90px;
    min-height: 38px;
    padding: 9px 11px;
    font-family: inherit;
    font-size: 12.5px;
    line-height: 1.5;
    color: #1f2937;
    resize: none;
    background: #f8fafc;
    border: 1px solid rgb(15 23 42 / 10%);
    border-radius: 10px;
    outline: none;
    transition: border-color 0.16s, box-shadow 0.16s;

    &:focus {
      border-color: color-mix(in srgb, var(--w-primary) 55%, transparent);
      box-shadow: 0 0 0 3px color-mix(in srgb, var(--w-primary) 12%, transparent);
    }
  }
}

.send-btn {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(135deg, var(--w-primary), color-mix(in srgb, var(--w-primary) 70%, #111));
  border: none;
  border-radius: 10px;
  transition: opacity 0.16s, transform 0.16s;

  &:disabled {
    cursor: not-allowed;
    opacity: 0.4;
  }

  &:not(:disabled):hover {
    transform: translateY(-1px);
  }
}

/* 动画 */
.panel-enter-active,
.panel-leave-active,
.bubble-enter-active,
.bubble-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.panel-enter-from,
.panel-leave-to {
  opacity: 0;
  transform: translateY(10px) scale(0.98);
}

.bubble-enter-from,
.bubble-leave-to {
  opacity: 0;
  transform: scale(0.8);
}

/* 满意度反馈 */
.msg-main {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  max-width: 78%;

  .bubble {
    max-width: 100%;
  }
}

.feedback-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.feedback-btn {
  width: 24px;
  height: 24px;
  padding: 0;
  font-size: 12px;
  line-height: 1;
  cursor: pointer;
  background: #fff;
  border: 1px solid rgb(15 23 42 / 8%);
  border-radius: 6px;
  opacity: 0.7;
  transition: opacity 0.14s, border-color 0.14s, background-color 0.14s;

  &:hover,
  &.active {
    background: color-mix(in srgb, var(--w-primary) 10%, #fff);
    border-color: color-mix(in srgb, var(--w-primary) 45%, transparent);
    opacity: 1;
  }
}

.feedback-row small {
  font-size: 10px;
  color: #94a3b8;
}

/* 深色模式（预览与嵌入共用） */
.widget-root.dark {
  .widget-panel {
    background: #0f172a;
    box-shadow: 0 24px 60px rgb(0 0 0 / 50%);

    &.embedded {
      border-color: rgb(148 163 184 / 18%);
    }
  }

  .panel-body {
    background: linear-gradient(
      180deg,
      color-mix(in srgb, var(--w-primary) 12%, #0f172a),
      #0f172a 120px
    );
  }

  .avatar-mini {
    background: #1e293b;
    border-color: rgb(148 163 184 / 16%);
  }

  .bubble {
    color: #e2e8f0;
    background: #1e293b;
    border-color: rgb(148 163 184 / 14%);
  }

  .bubble :deep(code) {
    background: rgb(148 163 184 / 14%);
  }

  .panel-foot {
    background: #111827;
    border-top-color: rgb(148 163 184 / 12%);
  }

  .panel-foot textarea {
    color: #e2e8f0;
    background: #1e293b;
    border-color: rgb(148 163 184 / 14%);
  }

  .feedback-btn {
    color: #e2e8f0;
    background: #1e293b;
    border-color: rgb(148 163 184 / 16%);
  }

  .state-box--error {
    color: #fca5a5;
    background: rgb(239 68 68 / 12%);
  }
}
</style>
