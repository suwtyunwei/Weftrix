/**
 * 「智能体配置预览」工作台的 AI 伴生逻辑。
 *
 * 前端不包含任何配置推演规则：
 * - 指令解析、冲突检测、沙箱测试全部调用后端 AI 接口；
 * - 本模块只负责流式呈现、补丁合并、防抖调度与状态管理。
 */
import { computed, getCurrentInstance, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  detectAgentConflicts,
  refineAgentConfig,
  runAgentSandbox,
  type AgentConfig,
  type AgentConflictItem
} from '@/api/agents'

export interface SandboxMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  streaming: boolean
  meta?: string
  /** 自动静默测试产生的气泡，下一次自动测试时替换 */
  auto?: boolean
}

const TYPE_TICK_MS = 16
const TYPE_CHARS_PER_TICK = 2
const CONFLICT_DEBOUNCE_MS = 900
const SANDBOX_DEBOUNCE_MS = 1500

function sleep(ms: number) {
  return new Promise<void>((resolve) => window.setTimeout(resolve, ms))
}

export function useAgentCopilot(
  config: Ref<AgentConfig | null>,
  active: Ref<boolean>
) {
  const instruction = ref('')
  const consoleFocused = ref(false)
  const submitting = ref(false)
  const reply = ref('')
  const replyTyping = ref(false)
  const instructionNotes = ref<string[]>([])
  const flashFields = ref<string[]>([])
  const conflicts = ref<AgentConflictItem[]>([])
  const checkingConflicts = ref(false)
  const fixingConflictId = ref('')
  const sandboxMessages = ref<SandboxMessage[]>([])
  const sandboxRunning = ref(false)
  const sandboxMeta = ref('等待配置同步')

  let instructionSeq = 0
  let conflictSeq = 0
  let sandboxSeq = 0
  let conflictTimer: number | undefined
  let sandboxTimer: number | undefined
  let flashTimer: number | undefined

  const consoleOpen = computed(
    () =>
      consoleFocused.value ||
      !!instruction.value ||
      submitting.value ||
      !!reply.value ||
      instructionNotes.value.length > 0
  )
  const conflictTargets = computed(
    () => new Set(conflicts.value.map((item) => item.target))
  )
  const hasConflicts = computed(() => conflicts.value.length > 0)

  function nextId(prefix: string) {
    return `${prefix}_${Date.now()}_${Math.random().toString(16).slice(2, 6)}`
  }

  async function typeText(
    text: string,
    apply: (value: string) => void,
    isStale: () => boolean
  ) {
    apply('')
    let index = 0
    while (index < text.length) {
      if (isStale()) return
      index = Math.min(text.length, index + TYPE_CHARS_PER_TICK)
      apply(text.slice(0, index))
      await sleep(TYPE_TICK_MS)
    }
  }

  /** 合并 AI 返回的补丁；保持 config 引用不变，触发表单与监听器更新 */
  function applyPatch(patch: Partial<AgentConfig> | undefined) {
    if (!config.value || !patch) return
    const changed = Object.keys(patch).filter(
      (key) => (patch as Record<string, unknown>)[key] !== undefined
    )
    if (!changed.length) return
    const next: Record<string, unknown> = { ...config.value }
    for (const key of changed) {
      const value = (patch as Record<string, unknown>)[key]
      next[key] = Array.isArray(value) ? [...value] : value
    }
    Object.assign(config.value, next)
    flashFields.value = changed
    if (flashTimer !== undefined) window.clearTimeout(flashTimer)
    flashTimer = window.setTimeout(() => {
      flashFields.value = []
    }, 1600)
  }

  async function submitInstruction() {
    const text = instruction.value.trim()
    if (!text || !config.value || submitting.value) return
    submitting.value = true
    replyTyping.value = true
    reply.value = ''
    instructionNotes.value = []
    const seq = ++instructionSeq
    try {
      const res = await refineAgentConfig(text, { ...config.value })
      if (seq !== instructionSeq || !active.value) return
      applyPatch(res.data.patch)
      instructionNotes.value = res.data.notes || []
      await typeText(
        res.data.reply || '配置已更新。',
        (value) => {
          reply.value = value
        },
        () => seq !== instructionSeq || !active.value
      )
      if (seq === instructionSeq) instruction.value = ''
    } catch {
      if (seq === instructionSeq) {
        reply.value = 'AI 解析暂时不可用，请稍后重试。'
        ElMessage.error('AI 指令解析失败')
      }
    } finally {
      if (seq === instructionSeq) {
        submitting.value = false
        replyTyping.value = false
      }
    }
  }

  async function checkConflicts(options: { silent?: boolean } = {}) {
    if (!config.value || !active.value) return
    const seq = ++conflictSeq
    checkingConflicts.value = true
    try {
      const res = await detectAgentConflicts(config.value)
      if (seq === conflictSeq && active.value) {
        conflicts.value = res.data.conflicts || []
      }
    } catch {
      if (!options.silent) ElMessage.error('AI 冲突检测失败')
    } finally {
      if (seq === conflictSeq) checkingConflicts.value = false
    }
  }

  function scheduleConflictCheck() {
    if (conflictTimer !== undefined) window.clearTimeout(conflictTimer)
    conflictTimer = window.setTimeout(() => {
      void checkConflicts({ silent: true })
    }, CONFLICT_DEBOUNCE_MS)
  }

  async function fixConflict(item: AgentConflictItem) {
    if (!config.value || fixingConflictId.value) return
    if (!item.fix || !Object.keys(item.fix).length) {
      ElMessage.info(item.suggestion || '当前冲突需要手动补充资源')
      return
    }
    fixingConflictId.value = item.id
    try {
      // 留出卡片收拢与发光动画的时间
      await sleep(520)
      if (!config.value) return
      applyPatch(item.fix)
      conflicts.value = conflicts.value.filter((row) => row.id !== item.id)
      ElMessage.success('AI 已按建议修复配置')
      if (conflictTimer !== undefined) window.clearTimeout(conflictTimer)
      conflictTimer = window.setTimeout(() => {
        void checkConflicts({ silent: true })
      }, 480)
    } finally {
      fixingConflictId.value = ''
    }
  }

  async function runSandbox(manual = false) {
    if (!config.value || !active.value) return
    const seq = ++sandboxSeq
    sandboxRunning.value = true
    // 自动静默测试只保留最新一条结果，避免聊天列表膨胀
    if (!manual) {
      sandboxMessages.value = sandboxMessages.value.filter((item) => !item.auto)
    } else {
      sandboxMessages.value.push({
        id: nextId('u'),
        role: 'user',
        content: '请基于最新配置做一次自检，并说明你的能力边界。',
        streaming: false
      })
    }
    const bubble: SandboxMessage = {
      id: nextId('a'),
      role: 'assistant',
      content: '',
      streaming: true,
      meta: manual ? '正在推演…' : '静默测试 · 正在推演…',
      auto: !manual
    }
    sandboxMessages.value.push(bubble)
    try {
      const res = await runAgentSandbox(
        config.value,
        manual ? '请说明你能提供的帮助与当前的能力边界。' : ''
      )
      if (seq !== sandboxSeq || !active.value) return
      await typeText(
        res.data.reply || '配置已就绪。',
        (value) => {
          bubble.content = value
        },
        () => seq !== sandboxSeq || !active.value
      )
      if (seq !== sandboxSeq) return
      bubble.streaming = false
      bubble.meta = `${manual ? '手动测试' : '静默测试'} · ${res.data.latency_ms}ms · ${res.data.tokens} tokens · ${res.data.model}`
      sandboxMeta.value = `最近同步 ${new Date().toLocaleTimeString('zh-CN', {
        hour12: false
      })}`
    } catch {
      if (seq === sandboxSeq) {
        bubble.streaming = false
        bubble.content = bubble.content || '沙箱推演失败，请点击「立即测试」重试。'
        bubble.meta = '沙箱推演失败'
      }
    } finally {
      if (seq === sandboxSeq) sandboxRunning.value = false
    }
  }

  function scheduleSandbox() {
    if (sandboxTimer !== undefined) window.clearTimeout(sandboxTimer)
    sandboxTimer = window.setTimeout(() => {
      void runSandbox()
    }, SANDBOX_DEBOUNCE_MS)
  }

  // 配置任意变更：900ms 后审查冲突，1500ms 后自动静默测试
  watch(
    config,
    () => {
      if (!active.value) return
      scheduleConflictCheck()
      scheduleSandbox()
    },
    { deep: true }
  )

  watch(
    active,
    (value) => {
      if (conflictTimer !== undefined) window.clearTimeout(conflictTimer)
      if (sandboxTimer !== undefined) window.clearTimeout(sandboxTimer)
      if (value) {
        void checkConflicts({ silent: true })
        void runSandbox()
      } else {
        instructionSeq += 1
        conflictSeq += 1
        sandboxSeq += 1
        reply.value = ''
        replyTyping.value = false
        instructionNotes.value = []
        conflicts.value = []
        sandboxMessages.value = []
        sandboxRunning.value = false
        sandboxMeta.value = '等待配置同步'
      }
    },
    { immediate: true }
  )

  function cleanup() {
    if (conflictTimer !== undefined) window.clearTimeout(conflictTimer)
    if (sandboxTimer !== undefined) window.clearTimeout(sandboxTimer)
    if (flashTimer !== undefined) window.clearTimeout(flashTimer)
    instructionSeq += 1
    conflictSeq += 1
    sandboxSeq += 1
  }

  if (getCurrentInstance()) onBeforeUnmount(cleanup)

  return {
    instruction,
    consoleFocused,
    consoleOpen,
    submitting,
    reply,
    replyTyping,
    instructionNotes,
    flashFields,
    conflicts,
    conflictTargets,
    hasConflicts,
    checkingConflicts,
    fixingConflictId,
    sandboxMessages,
    sandboxRunning,
    sandboxMeta,
    submitInstruction,
    checkConflicts,
    fixConflict,
    runSandbox,
    applyPatch,
    cleanup
  }
}
