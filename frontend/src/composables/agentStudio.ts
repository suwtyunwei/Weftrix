/**
 * 智能体工坊的模块级状态。
 *
 * 生成一次配置通常需要 1~3 分钟，若状态放在组件内，用户切到其他页面时
 * 组件卸载会丢掉进度与结果。这里把状态与请求提升到模块作用域（单例），
 * 路由来回切换后再次进入页面仍能恢复「生成中 / 预览 / 成功」状态，
 * 后台请求也会继续完成。
 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  cancelAgentGeneration,
  createAgent,
  generateAgent,
  generateAgentFromFiles,
  getAgentCatalog,
  type AgentCapabilityPreset,
  type AgentCatalog,
  type AgentConfig,
  type AgentCreated
} from '@/api/agents'
import { listModels } from '@/api/models'
import type { ModelConfig } from '@/types'

export type StudioStage = 'idle' | 'generating' | 'preview' | 'created'

export const STUDIO_STEPS = [
  { title: '解析需求', desc: '理解场景、目标与约束' },
  { title: '匹配能力', desc: '检索 MCP / 插件 / 技能 / 知识库' },
  { title: '生成配置', desc: '编写提示词与工作流程' },
  { title: '校验配置', desc: '校验能力可用性与参数' }
]

/** 附件选择框允许的格式：与后端解析器保持一致，另加图片 */
export const STUDIO_ACCEPT =
  '.pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.json,.log,.html,.htm,image/*'

export const MAX_ATTACHMENTS = 6
const MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
const ALLOWED_SUFFIXES = [
  '.pdf',
  '.docx',
  '.xlsx',
  '.pptx',
  '.txt',
  '.md',
  '.csv',
  '.json',
  '.log',
  '.html',
  '.htm',
  '.png',
  '.jpg',
  '.jpeg',
  '.webp',
  '.gif',
  '.bmp'
]

/** 能力智能预判：根据需求关键词推荐并预选插件 / 技能 / 知识库 */
export interface CapabilitySuggestion {
  key: string
  type: 'plugin' | 'skill' | 'kb'
  id: string
  label: string
  icon: string
}

export interface StudioAttachment {
  id: string
  file: File
  name: string
  size: number
  isImage: boolean
  previewUrl?: string
}

const stage = ref<StudioStage>('idle')
const prompt = ref('')
const attachments = ref<StudioAttachment[]>([])
const modelId = ref('')
const models = ref<ModelConfig[]>([])
const stepIndex = ref(0)
const elapsedSec = ref(0)
const preview = ref<AgentConfig | null>(null)
const warnings = ref<string[]>([])
const catalog = ref<AgentCatalog | null>(null)
const catalogLoading = ref(false)
const creating = ref(false)
const created = ref<AgentCreated | null>(null)
const capabilitySuggestions = ref<CapabilitySuggestion[]>([])
const dismissedCapabilities = ref<string[]>([])
const capabilityGap = ref('')

const selectedCapabilities = computed(() =>
  capabilitySuggestions.value.filter(
    (item) => !dismissedCapabilities.value.includes(item.key)
  )
)

function makeSuggestion(
  type: CapabilitySuggestion['type'],
  id: string,
  label: string
): CapabilitySuggestion {
  return {
    key: `${type}:${id}`,
    type,
    id,
    label,
    icon: type === 'plugin' ? '📊' : type === 'skill' ? '⚡' : '📚'
  }
}

/**
 * 基于关键词做轻量能力预判。
 * 只读取本地目录、不阻塞输入；推荐结果会默认勾选，用户可逐个移除。
 */
function analyzeCapabilities(text: string) {
  const value = text.trim()
  if (!value) {
    capabilitySuggestions.value = []
    dismissedCapabilities.value = []
    capabilityGap.value = ''
    return
  }
  if (value.length < 4) {
    capabilitySuggestions.value = []
    capabilityGap.value = ''
    return
  }
  // 生成过程中保留已预判的能力与缺口，供进度条展示，不重新计算
  if (stage.value !== 'idle') return
  const items = catalog.value
  if (!items) return

  const picks: CapabilitySuggestion[] = []
  const seen = new Set<string>()
  const add = (item: CapabilitySuggestion) => {
    if (seen.has(item.key)) return
    seen.add(item.key)
    picks.push(item)
  }
  const pluginCount = () => picks.filter((item) => item.type === 'plugin').length

  let gap = ''
  const pluginDomains = [
    {
      test: /excel|表格|报表|csv|xlsx/i,
      name: /excel|表格|报表|csv|xlsx|数据/i,
      gap: '未找到 Excel / 表格处理插件，将使用默认大模型回答'
    },
    {
      test: /物流|快递|订单|运单|配送/i,
      // 不使用宽泛的「查询」，避免命中「平台配置查询」等无关插件
      name: /物流|快递|订单|运单|配送/i,
      gap: '未找到物流 / 订单查询插件，将使用默认大模型回答'
    },
    {
      test: /天气|气温|气象|降雨/i,
      name: /天气|气温|气象|降雨/i,
      gap: '未找到天气查询插件，将使用默认大模型回答'
    },
    {
      test: /文档|word|docx|报告|公文|方案|ppt|演示|幻灯/i,
      name: /office|文档|word|excel|ppt|办公/i,
      gap: '未找到文档处理插件，将使用默认大模型回答'
    },
    {
      test: /客服|售后|工单|话术/i,
      name: /客服|售后|工单|话术/i,
      gap: ''
    }
  ]
  const plugins = (items.plugins || []).filter((item) => item.enabled !== false)
  // 名称 + 描述一起匹配，避免「Office 文档工具」这类描述里才含 Excel 的能力漏判
  const pluginText = (item: { name: string; description?: string }) =>
    `${item.name} ${item.description || ''}`
  for (const domain of pluginDomains) {
    if (pluginCount() >= 2) break
    if (!domain.test.test(value)) continue
    const hit = plugins.find((item) => domain.name.test(pluginText(item)))
    if (hit) {
      add(makeSuggestion('plugin', hit.id, hit.name))
    } else if (domain.gap && !gap) {
      gap = domain.gap
    }
  }
  // 用户直接点名某个插件时优先预选
  if (pluginCount() < 2) {
    for (const plugin of plugins) {
      if (pluginCount() >= 2) break
      if (value.includes(plugin.name)) add(makeSuggestion('plugin', plugin.id, plugin.name))
    }
  }

  const skills = (items.skills || []).filter((item) => item.enabled !== false)
  if (/分析|统计|趋势|报告|总结|洞察|客服|话术/.test(value)) {
    const hit = skills.find((item) =>
      /分析|统计|趋势|报告|总结|洞察|客服|话术|数据/.test(
        `${item.name} ${item.description || ''}`
      )
    )
    if (hit) add(makeSuggestion('skill', hit.id, hit.name))
  }

  const datasets = (items.datasets || []).filter((item) => item.enabled !== false)
  // 仅在用户明确表达知识库诉求时推荐，避免把无关知识库硬塞给业务需求
  if (datasets.length && /知识库|文档|资料|pdf|手册|产品|问答/i.test(value)) {
    const hit = datasets.find((item) => value.includes(item.name))
    if (hit) add(makeSuggestion('kb', hit.id, hit.name))
    else if (datasets.length === 1) add(makeSuggestion('kb', datasets[0].id, datasets[0].name))
  }

  capabilitySuggestions.value = picks.slice(0, 4)
  capabilityGap.value = gap
  // 清掉已经不在推荐列表中的移除记录
  dismissedCapabilities.value = dismissedCapabilities.value.filter((key) =>
    picks.some((item) => item.key === key)
  )
}

function dismissCapability(key: string) {
  if (!dismissedCapabilities.value.includes(key)) {
    dismissedCapabilities.value.push(key)
  }
}

function buildCapabilityPreset(): AgentCapabilityPreset | undefined {
  const chosen = selectedCapabilities.value
  if (!chosen.length) return undefined
  return {
    plugin_ids: chosen.filter((item) => item.type === 'plugin').map((item) => item.id),
    skill_ids: chosen.filter((item) => item.type === 'skill').map((item) => item.id),
    kb_dataset_id:
      chosen.find((item) => item.type === 'kb')?.id ?? null
  }
}

let stepTimer: number | undefined
let clockTimer: number | undefined
// 每次生成的唯一标识：取消/重置后旧请求的回调不得影响新一轮生成
let generationRunId = 0

function clearTimers() {
  if (stepTimer !== undefined) window.clearInterval(stepTimer)
  if (clockTimer !== undefined) window.clearInterval(clockTimer)
  stepTimer = undefined
  clockTimer = undefined
}

function delay(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

/**
 * 生成任务快照：生成通常需要 1~3 分钟，刷新页面会丢失内存中的请求与进度。
 * 这里把需求与起始时间写入 sessionStorage，刷新后恢复「生成中」界面并重新发起
 * 同一次配置生成（生成接口无副作用），避免用户看到进度条凭空消失。
 */
const PENDING_KEY = 'agent-studio.pending-generation'
const PENDING_TTL_MS = 5 * 60 * 1000

interface PendingGeneration {
  prompt: string
  modelId: string
  preset?: AgentCapabilityPreset
  startedAt: number
}

const resumedGeneration = ref(false)

function readPendingGeneration(): PendingGeneration | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.sessionStorage.getItem(PENDING_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as PendingGeneration
    if (!parsed?.prompt || !parsed?.startedAt) return null
    if (Date.now() - parsed.startedAt > PENDING_TTL_MS) {
      window.sessionStorage.removeItem(PENDING_KEY)
      return null
    }
    return parsed
  } catch {
    return null
  }
}

function savePendingGeneration(snapshot: PendingGeneration) {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(PENDING_KEY, JSON.stringify(snapshot))
  } catch {
    /* 隐私模式等场景不可写时忽略，不影响正常生成 */
  }
}

function clearPendingGeneration() {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.removeItem(PENDING_KEY)
  } catch {
    /* 忽略清理失败 */
  }
}

async function ensureCatalog() {
  if (catalog.value || catalogLoading.value) return
  catalogLoading.value = true
  try {
    const [catalogRes, modelsRes] = await Promise.allSettled([
      getAgentCatalog(),
      listModels()
    ])
    if (catalogRes.status === 'fulfilled') catalog.value = catalogRes.value.data
    if (modelsRes.status === 'fulfilled') models.value = modelsRes.value.data
  } catch {
    /* 目录读取失败时仍可生成，只是无法在下拉中调整能力 */
  } finally {
    catalogLoading.value = false
  }
}

function isImageFile(file: File) {
  return (
    file.type.startsWith('image/') ||
    /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name || '')
  )
}

function addFiles(list: File[]) {
  let rejected = 0
  for (const file of list) {
    if (attachments.value.length >= MAX_ATTACHMENTS) {
      ElMessage.warning(`最多上传 ${MAX_ATTACHMENTS} 个附件`)
      break
    }
    const name = file.name || '未命名附件'
    const suffix = name.includes('.') ? `.${name.split('.').pop()!.toLowerCase()}` : ''
    if (!ALLOWED_SUFFIXES.includes(suffix)) {
      rejected += 1
      continue
    }
    if (file.size > MAX_ATTACHMENT_BYTES) {
      ElMessage.warning(`${name} 超过 20MB，已跳过`)
      continue
    }
    const duplicated = attachments.value.some(
      (item) =>
        item.name === name &&
        item.size === file.size &&
        item.file.lastModified === file.lastModified
    )
    if (duplicated) continue
    const image = isImageFile(file)
    attachments.value.push({
      id: `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`,
      file,
      name,
      size: file.size,
      isImage: image,
      previewUrl: image ? URL.createObjectURL(file) : undefined
    })
  }
  if (rejected) {
    ElMessage.warning('部分文件格式不支持，已跳过（支持 PDF / Word / Excel / PPT / 文本 / 图片）')
  }
}

function removeAttachment(id: string) {
  const target = attachments.value.find((item) => item.id === id)
  if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl)
  attachments.value = attachments.value.filter((item) => item.id !== id)
}

function clearAttachments() {
  attachments.value.forEach((item) => {
    if (item.previewUrl) URL.revokeObjectURL(item.previewUrl)
  })
  attachments.value = []
}

async function generate() {
  await runGeneration()
}

/** 取消当前生成：中断请求、停止进度计时并清空刷新恢复快照 */
function cancelGeneration() {
  if (stage.value !== 'generating') return
  generationRunId += 1
  cancelAgentGeneration()
  clearTimers()
  clearPendingGeneration()
  stage.value = 'idle'
  stepIndex.value = 0
  elapsedSec.value = 0
  resumedGeneration.value = false
  ElMessage.info('已取消生成')
}

async function runGeneration(resume?: PendingGeneration) {
  const text = (resume?.prompt ?? prompt.value).trim()
  if (!text && !attachments.value.length) {
    ElMessage.warning('请先描述要创建的智能体，或上传参考文件')
    return
  }
  if (stage.value === 'generating' && !resume) return

  const startedAt = resume?.startedAt ?? Date.now()
  const preset = resume?.preset ?? buildCapabilityPreset()
  const model = (resume ? resume.modelId : modelId.value) || ''
  const files = attachments.value.map((item) => item.file)
  // 含附件的生成无法在刷新后恢复文件，仅对纯文本任务保存快照
  if (!files.length) {
    savePendingGeneration({ prompt: text, modelId: model, preset, startedAt })
  }

  const runId = ++generationRunId
  stage.value = 'generating'
  resumedGeneration.value = !!resume
  elapsedSec.value = Math.max(0, Math.floor((Date.now() - startedAt) / 1000))
  stepIndex.value = Math.min(
    STUDIO_STEPS.length - 1,
    Math.floor(elapsedSec.value / 1.6)
  )
  preview.value = null
  created.value = null
  warnings.value = []
  clearTimers()
  stepTimer = window.setInterval(() => {
    if (stepIndex.value < STUDIO_STEPS.length - 1) stepIndex.value += 1
  }, 1600)
  clockTimer = window.setInterval(() => {
    elapsedSec.value += 1
  }, 1000)

  try {
    // 未选择的参数保持省略，避免改变既有调用签名
    const res = files.length
      ? preset
        ? await generateAgentFromFiles(text, files, model || undefined, preset)
        : model
          ? await generateAgentFromFiles(text, files, model)
          : await generateAgentFromFiles(text, files)
      : preset
        ? await generateAgent(text, model || undefined, preset)
        : model
          ? await generateAgent(text, model)
          : await generateAgent(text)
    // 请求返回前用户已取消：丢弃结果，不再进入预览
    if (stage.value !== 'generating' || runId !== generationRunId) return
    preview.value = { ...res.data.config }
    warnings.value = res.data.warnings || []
    if (stepTimer !== undefined) window.clearInterval(stepTimer)
    stepTimer = undefined
    stepIndex.value = STUDIO_STEPS.length - 1
    await delay(420)
    // 期间若已重置（如离开页面 / 重新开始），不再推进状态
    if (stage.value !== 'generating' || runId !== generationRunId) return
    stage.value = 'preview'
    clearPendingGeneration()
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
  } catch {
    // 用户主动取消（请求中断）时保持静默，不提示“生成失败”
    if (stage.value !== 'generating' || runId !== generationRunId) return
    stage.value = 'idle'
    clearPendingGeneration()
    ElMessage.error('生成失败，请稍后重试')
  } finally {
    // 仅当前轮次可以清理计时器，避免误伤取消后立即发起的新一轮生成
    if (runId === generationRunId) clearTimers()
  }
}

/**
 * 页面刷新后恢复生成：读取快照并重新发起同一任务。
 * 仅在空闲态调用，避免覆盖正在进行的请求。
 */
export async function resumePendingGeneration() {
  if (stage.value !== 'idle') return
  const snapshot = readPendingGeneration()
  if (!snapshot) return
  prompt.value = snapshot.prompt
  modelId.value = snapshot.modelId
  await runGeneration(snapshot)
}

async function confirmCreate() {
  if (!preview.value) return
  if (!preview.value.name.trim()) {
    ElMessage.warning('智能体名称不能为空')
    return
  }
  creating.value = true
  try {
    const res = await createAgent(preview.value)
    created.value = res.data
    stage.value = 'created'
    ElMessage.success('智能体创建成功')
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
  } finally {
    creating.value = false
  }
}

function resetAll() {
  if (stage.value === 'generating') {
    generationRunId += 1
    cancelAgentGeneration()
  }
  clearTimers()
  clearAttachments()
  stage.value = 'idle'
  prompt.value = ''
  modelId.value = ''
  preview.value = null
  created.value = null
  warnings.value = []
  stepIndex.value = 0
  elapsedSec.value = 0
  capabilitySuggestions.value = []
  dismissedCapabilities.value = []
  capabilityGap.value = ''
  resumedGeneration.value = false
  clearPendingGeneration()
}

function onKbChange(value: string | null) {
  if (!preview.value) return
  const hit = (catalog.value?.datasets || []).find((item) => item.id === value)
  preview.value.kb_dataset_name = hit?.name || ''
  if (!value) {
    preview.value.citation_enabled = false
    preview.value.suggest_enabled = false
  }
}

export function useAgentStudio() {
  return {
    stage,
    prompt,
    attachments,
    modelId,
    models,
    stepIndex,
    elapsedSec,
    preview,
    warnings,
    catalog,
    catalogLoading,
    creating,
    created,
    capabilitySuggestions,
    selectedCapabilities,
    capabilityGap,
    resumedGeneration,
    analyzeCapabilities,
    dismissCapability,
    addFiles,
    removeAttachment,
    clearAttachments,
    ensureCatalog,
    generate,
    cancelGeneration,
    resumePendingGeneration,
    confirmCreate,
    resetAll,
    onKbChange
  }
}
