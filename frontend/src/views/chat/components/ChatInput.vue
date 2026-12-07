<template>
  <div class="chat-input">
    <!-- 待发送的图片预览 -->
    <div v-if="images.length" class="preview-row">
      <div v-for="(img, i) in images" :key="i" class="preview-item">
        <el-image :src="img.previewUrl" fit="cover" class="preview-img" />
        <el-icon class="remove-icon" @click="removeImage(i)"><Close /></el-icon>
      </div>
    </div>

    <!-- 待发送的附件列表 -->
    <div v-if="attachments.length" class="preview-row">
      <el-tag
        v-for="(f, i) in attachments"
        :key="i"
        closable
        type="info"
        class="attachment-tag"
        @close="removeAttachment(i)"
      >
        <el-icon style="margin-right: 4px"><Document /></el-icon>{{ f.name }}
      </el-tag>
    </div>

    <div class="composer" :class="{ focused }">
      <el-input
        v-model="text"
        type="textarea"
        :autosize="{ minRows: 2, maxRows: 8 }"
        resize="none"
        class="composer-textarea"
        placeholder="输入你的问题，我可以帮你查询资源、分析故障、生成处置建议…"
        @keydown="onKeydown"
        @paste="onPaste"
        @focus="focused = true"
        @blur="onBlur"
      />

      <!-- /team 命令提示：说明用法、缺少目标或未开启协作时即时引导 -->
      <div
        v-if="teamCommandTip"
        class="team-command-tip"
        :class="{ warn: teamCommandWarn }"
      >
        <el-icon><Share /></el-icon>
        <span>{{ teamCommandTip }}</span>
      </div>

      <div class="composer-bar">
        <div class="composer-tools">
          <!-- 图片上传（多选 + 预览，不自动上传） -->
          <el-upload
            :show-file-list="false"
            :auto-upload="false"
            multiple
            accept="image/png,image/jpeg,image/webp,image/gif"
            :on-change="onImageChange"
            class="upload-btn"
          >
            <button type="button" class="icon-btn" title="上传图片">
              <el-icon><Picture /></el-icon>
            </button>
          </el-upload>

          <!-- 附件上传（多选，不自动上传） -->
          <el-upload
            :show-file-list="false"
            :auto-upload="false"
            multiple
            :on-change="onAttachmentChange"
            class="upload-btn"
          >
            <button type="button" class="icon-btn" title="上传附件">
              <el-icon><Paperclip /></el-icon>
            </button>
          </el-upload>

          <!-- 助手模式：Chat 纯对话 / Agent 可调用工具执行任务 -->
          <div class="assistant-mode" role="group" aria-label="助手模式">
            <button
              type="button"
              class="assistant-mode-btn"
              :class="{ active: assistantMode === 'chat' }"
              data-testid="mode-chat"
              title="Chat 聊天助手：你问我答的对话式 AI，具备多轮对话与上下文记忆，但不调用任何外部工具"
              @click="assistantMode = 'chat'"
            >
              <el-icon><ChatDotRound /></el-icon>
              <span>Chat</span>
            </button>
            <button
              type="button"
              class="assistant-mode-btn"
              :class="{ active: assistantMode === 'agent' }"
              data-testid="mode-agent"
              :disabled="agentAllowed === false"
              :title="
                agentAllowed === false
                  ? '当前账号未开通 Agent 模式（chat.agent），请联系管理员分配权限'
                  : 'Agent 智能体：可自主拆解任务并调用已配置的工具（如 list_hosts、run_playbook）执行操作'
              "
              @click="agentAllowed !== false && (assistantMode = 'agent')"
            >
              <el-icon><MagicStick /></el-icon>
              <span>Agent</span>
            </button>
          </div>

          <button
            type="button"
            class="thinking-btn web-search-btn"
            :class="{ active: webSearch }"
            data-testid="web-search-toggle"
            :title="
              webSearch
                ? `联网搜索已开启（${webSearchLabel || '内置搜索'}）：与「联网搜索」插件同步，模型可调用内置 web_search / web_fetch`
                : webSearchAvailable
                  ? webSearchCanControl
                    ? `联网搜索：点击开启，会同时启用「联网搜索」插件（${webSearchLabel || '内置搜索'}）`
                    : `联网搜索已关闭（${webSearchLabel || '内置搜索'}）：当前账号无插件管理权限，请联系管理员开启`
                  : '联网搜索不可用：未配置搜索凭据（缺少 DeepSeek API Key，平台搜索引擎也未启用），请联系管理员'
            "
            @click="toggleWebSearch"
          >
            <el-icon><Search /></el-icon>
            <span>联网搜索</span>
            <i class="state-dot" />
          </button>

          <button
            type="button"
            class="thinking-btn"
            :class="{ active: showWebSources !== false }"
            data-testid="web-sources-toggle"
            :title="
              showWebSources !== false
                ? '联网搜索来源已显示：点击后不再展示对话中的来源卡片'
                : '联网搜索来源已隐藏：点击恢复展示'
            "
            @click="emit('update:showWebSources', showWebSources === false)"
          >
            <el-icon><Link /></el-icon>
            <span>搜索来源</span>
            <i class="state-dot" />
          </button>

          <button
            type="button"
            class="thinking-btn"
            :class="{ active: thinking }"
            data-testid="thinking-toggle"
            :title="thinking ? '思考模式已开启：模型先推理再回答' : '思考模式已关闭：直接输出答案'"
            @click="thinking = !thinking"
          >
            <el-icon><Opportunity /></el-icon>
            <span>思考模式</span>
            <i class="state-dot" />
          </button>

          <!-- 对话内快捷添加记忆：🧠+ -->
          <el-popover
            v-model:visible="memoryOpen"
            placement="top-start"
            :width="296"
            trigger="click"
            popper-class="memory-add-popper"
          >
            <template #reference>
              <button
                type="button"
                class="icon-btn memory-add-btn"
                data-testid="memory-add"
                title="添加记忆（🧠+）"
              >
                <span class="memory-add-emoji">🧠</span>
                <span class="memory-add-plus">+</span>
              </button>
            </template>
            <div class="memory-add-panel">
              <div class="memory-add-head">
                <span class="memory-add-orb">🧠</span>
                <div class="memory-add-copy">
                  <strong>让助手记住</strong>
                  <small>保存后会在相关对话中自动引用</small>
                </div>
              </div>
              <el-input
                v-model="memoryDraft"
                size="small"
                maxlength="120"
                placeholder="例如：我负责支付系统"
                @keydown.enter.prevent="submitMemory"
              />
              <div class="memory-add-actions">
                <button type="button" class="memory-cancel" @click="memoryOpen = false">
                  取消
                </button>
                <button
                  type="button"
                  class="memory-save"
                  :disabled="!memoryDraft.trim() || memorySaving"
                  @click="submitMemory"
                >
                  {{ memorySaving ? '保存中…' : '记住' }}
                </button>
              </div>
              <div v-if="memorySaved" class="memory-add-success">
                <span>✓</span> 已记住，可在顶部 🧠 角标查看
              </div>
              <p v-else class="memory-add-hint">写入后可在对话顶部 🧠 角标中查看</p>
            </div>
          </el-popover>

          <!-- 权限预设：控制本次对话允许执行的工具范围（Chat 模式不调用工具，隐藏该入口） -->
          <div v-if="assistantMode === 'agent'" ref="modeWrap" class="mode-wrap">
            <button
              type="button"
              class="mode-btn"
              :class="`mode-${accessMode}`"
              data-testid="access-mode-trigger"
              :title="`权限预设：${currentMode.label}`"
              @click="modeOpen = !modeOpen"
            >
              <el-icon><component :is="currentMode.icon" /></el-icon>
              <span>{{ currentMode.label }}</span>
              <el-icon class="mode-chevron" :class="{ open: modeOpen }"><ArrowDown /></el-icon>
            </button>
            <transition name="mode-pop">
              <div v-if="modeOpen" class="mode-menu">
                <div class="mode-menu-title">权限预设</div>
                <button
                  v-for="m in ACCESS_MODES"
                  :key="m.value"
                  type="button"
                  class="mode-item"
                  :class="{ active: accessMode === m.value }"
                  @click="chooseMode(m.value)"
                >
                  <span class="mode-item-icon" :style="{ color: m.color, background: m.bg }">
                    <el-icon><component :is="m.icon" /></el-icon>
                  </span>
                  <span class="mode-item-body">
                    <span class="mode-item-label">
                      {{ m.label }}
                      <el-icon v-if="accessMode === m.value" class="mode-check"><Select /></el-icon>
                    </span>
                    <span class="mode-item-desc">{{ m.desc }}</span>
                  </span>
                </button>
                <div class="mode-menu-foot">工具调用前按预设校验，拦截记录会写入运行轨迹</div>
              </div>
            </transition>
          </div>

          <span class="composer-hint">
            {{
              sending
                ? `正在生成中，点击右侧红色按钮可停止${queued ? `（已排队 ${queued} 条）` : ''}`
                : 'Enter 发送 · Shift + Enter 换行 · 支持粘贴图片 / 文件'
            }}
          </span>
        </div>

        <button
          v-if="sending"
          type="button"
          class="send-btn stop-btn"
          title="停止生成"
          @click="emit('cancel')"
        >
          <el-icon><VideoPause /></el-icon>
          <span>停止</span>
        </button>
        <button
          v-else
          type="button"
          class="send-btn"
          :disabled="!canSend"
          :title="canSend ? 'Enter 发送' : '输入内容后可发送'"
          @click="handleSend"
        >
          <el-icon><Promotion /></el-icon>
          <span>发送</span>
        </button>
      </div>
    </div>
  </div>

  <!-- 完全访问风险确认：解除工具限制前必须显式确认，避免误开高危权限 -->
  <el-dialog
    v-model="fullAccessVisible"
    width="480px"
    align-center
    append-to-body
    class="full-access-dialog"
    :show-close="false"
    :close-on-click-modal="false"
  >
    <div class="fa-hero">
      <span class="fa-icon"><el-icon><Unlock /></el-icon></span>
      <div class="fa-copy">
        <h3>切换到「完全访问」？</h3>
        <p>该模式会解除工具调用限制，请确认当前会话与工作区可信后再继续。</p>
      </div>
    </div>
    <ul class="fa-risks">
      <li><span class="dot" />可调用全部已启用的 MCP 与插件工具，包含写文件、执行命令等操作</li>
      <li><span class="dot" />不再按「只读 / 工作区内修改」规则拦截高危工具</li>
      <li><span class="dot" />建议仅在受控环境或临时排障时使用，完成后及时切回</li>
    </ul>
    <div class="fa-note">切换只影响之后发送的消息，可随时在输入框左侧改回其他预设。</div>
    <div class="fa-actions">
      <el-button @click="fullAccessVisible = false">保留当前设置</el-button>
      <el-button type="danger" @click="applyFullAccess">确认切换</el-button>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ArrowDown,
  ChatDotRound,
  Close,
  Document,
  FolderOpened,
  Lock,
  MagicStick,
  Opportunity,
  Paperclip,
  Link,
  Picture,
  Promotion,
  Search,
  Select,
  Share,
  Unlock,
  VideoPause
} from '@element-plus/icons-vue'
import type { UploadFile } from 'element-plus'
import { getWebSearchStatus, setWebSearchState } from '@/api/webSearch'
import { createMemoryItem, type MemoryItem } from '@/api/memory'

const props = defineProps<{
  /** 当前是否正在回复 */
  sending: boolean
  /** 当前会话排队中的消息数 */
  queued?: number
  /** 多 Agent 协作是否已开启 */
  teamEnabled?: boolean
  /** 多 Agent 协作触发方式 */
  teamTrigger?: 'command' | 'always'
  /** 当前账号是否拥有 Agent 模式权限（chat.agent） */
  agentAllowed?: boolean
  /** 对话中是否展示联网搜索来源卡片 */
  showWebSources?: boolean
}>()

type AccessMode = 'readonly' | 'workspace' | 'full'
/** 助手模式：chat 纯对话（不调用工具）/ agent 可规划并调用工具 */
type AssistantMode = 'chat' | 'agent'

const emit = defineEmits<{
  (e: 'send', payload: {
    text: string
    images: File[]
    attachments: File[]
    thinking: boolean
    accessMode: AccessMode
    mode: AssistantMode
    /** 团队协作开关：本次消息强制走多 Agent */
    team?: boolean
    /** 联网搜索开关：本次消息先检索真实网页 */
    webSearch?: boolean
  }): void
  /** 用户点击「停止生成」按钮 */
  (e: 'cancel'): void
  /** 切换对话中「联网搜索来源」卡片的显示 */
  (e: 'update:showWebSources', value: boolean): void
  /** 用户在输入框内手动添加了一条记忆 */
  (e: 'memory-created', item: MemoryItem): void
}>()

const THINKING_KEY = 'aiops-chat-thinking'
const ACCESS_KEY = 'chat.access_mode'
const ASSISTANT_MODE_KEY = 'chat.assistant_mode'

// 文件类操作意图识别：只读模式下提前提醒没有权限
const FILE_ACTION_RE = /(新建|创建|写入|写到|保存|生成|修改|更新|删除|重命名|移动|追加|落盘|建个)/i
const FILE_TARGET_RE = /(文件|目录|文件夹|工作区|file|folder)/i

// 权限预设：决定本次运行允许模型调用哪些工具（后端逐次校验）
const ACCESS_MODES = [
  {
    value: 'readonly' as AccessMode,
    label: '只读',
    desc: '仅允许查询类工具，写操作与执行类工具被拦截',
    icon: Lock,
    color: '#e6a23c',
    bg: 'rgb(230 162 60 / 12%)'
  },
  {
    value: 'workspace' as AccessMode,
    label: '工作区内修改',
    desc: '允许常规操作，删除 / 执行 / 重启等高危操作被拦截',
    icon: FolderOpened,
    color: '#5d87ff',
    bg: 'rgb(93 135 255 / 12%)'
  },
  {
    value: 'full' as AccessMode,
    label: '完全访问',
    desc: '不做限制，可调用全部已启用的 MCP 与插件工具',
    icon: Unlock,
    color: '#f56c6c',
    bg: 'rgb(245 108 108 / 12%)'
  }
]

const text = ref('')
const focused = ref(false)
// 思考模式：开启时模型先输出推理过程，关闭时直接回答
const thinking = ref(localStorage.getItem(THINKING_KEY) !== '0')
watch(thinking, (v) => localStorage.setItem(THINKING_KEY, v ? '1' : '0'))

// 对话内快捷添加记忆
const memoryOpen = ref(false)
const memoryDraft = ref('')
const memorySaving = ref(false)
const memorySaved = ref(false)
let memoryDoneTimer: number | undefined

watch(memoryOpen, (open) => {
  if (!open) memorySaved.value = false
})

async function submitMemory() {
  const content = memoryDraft.value.trim()
  if (!content || memorySaving.value) return
  memorySaving.value = true
  try {
    const res = await createMemoryItem(content, 'fact')
    emit('memory-created', res.data)
    ElMessage.success({ message: `已记住：${res.data.content}`, duration: 2200 })
    memorySaved.value = true
    memoryDraft.value = ''
    window.clearTimeout(memoryDoneTimer)
    memoryDoneTimer = window.setTimeout(() => {
      memorySaved.value = false
      memoryOpen.value = false
    }, 1200)
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || '保存记忆失败，请稍后重试')
  } finally {
    memorySaving.value = false
  }
}

// 联网搜索开关：状态与「联网搜索」插件（dsh-web-search）双向同步，
// 开关读写插件启停，因此不再使用本地 localStorage 记录。
const webSearch = ref(false)
const webSearchAvailable = ref(false)
const webSearchCanControl = ref(false)
const webSearchLabel = ref('')
const webSearchToggling = ref(false)

async function toggleWebSearch() {
  if (!webSearchAvailable.value) {
    ElMessage.warning(
      '联网搜索不可用：请升级 dsh CLI 至 0.2.2-rc.5 及以上，或联系管理员'
    )
    return
  }
  if (!webSearchCanControl.value) {
    ElMessage.warning('没有插件管理权限，无法同步联网搜索插件状态')
    return
  }
  if (webSearchToggling.value) return
  const next = !webSearch.value
  webSearchToggling.value = true
  try {
    const res = await setWebSearchState(next)
    webSearch.value = res.data.enabled
    webSearchAvailable.value = res.data.available
    webSearchLabel.value = res.data.provider_label || res.data.provider
    ElMessage.success(
      res.data.enabled ? '联网搜索已开启（已同步启用插件）' : '联网搜索已关闭（已同步停用插件）'
    )
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || '联网搜索状态同步失败')
  } finally {
    webSearchToggling.value = false
  }
}
const accessMode = ref<AccessMode>(
  (localStorage.getItem(ACCESS_KEY) as AccessMode) || 'workspace'
)
// 完全访问确认弹窗：仅在从低权限切换到 full 时出现
const fullAccessVisible = ref(false)
// 助手模式：Chat 纯对话 / Agent 可调用工具；默认 Agent，但无 chat.agent 权限时固定为 Chat
const assistantMode = ref<AssistantMode>(
  localStorage.getItem(ASSISTANT_MODE_KEY) === 'chat' || props.agentAllowed === false
    ? 'chat'
    : 'agent'
)
watch(assistantMode, (v) => localStorage.setItem(ASSISTANT_MODE_KEY, v))
// 权限被回收时立即退回 Chat，避免继续以 Agent 模式发起请求
watch(
  () => props.agentAllowed,
  (allowed) => {
    if (allowed === false) assistantMode.value = 'chat'
  }
)
// 供父组件在「建议切换 Agent 模式」卡片点击时同步输入框模式
function setMode(mode: AssistantMode) {
  if (mode === 'agent' && props.agentAllowed === false) return
  assistantMode.value = mode
}
/** 供父组件把推荐问题等外部文本填入输入框（不自动发送） */
function setText(value: string) {
  text.value = value
}
/** 供父组件点击推荐问题后直接发送 */
function sendText(value: string) {
  if (props.sending || !value?.trim()) return
  text.value = value
  void handleSend()
}
defineExpose({ setMode, setText, sendText })
const modeOpen = ref(false)
const modeWrap = ref<HTMLElement | null>(null)
const currentMode = computed(
  () => ACCESS_MODES.find((m) => m.value === accessMode.value) ?? ACCESS_MODES[1]!
)
// 图片带本地预览地址
const images = ref<{ file: File; previewUrl: string }[]>([])
const attachments = ref<File[]>([])

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    handleSend()
  }
}

onMounted(async () => {
  try {
    const res = await getWebSearchStatus()
    webSearchAvailable.value = res.data.available
    webSearchCanControl.value = res.data.can_control
    webSearch.value = res.data.enabled
    webSearchLabel.value = res.data.provider_label || res.data.provider
  } catch {
    webSearchAvailable.value = false
    webSearch.value = false
  }
})

function onBlur() {
  focused.value = false
}

onMounted(() => document.addEventListener('click', onDocClick))
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocClick)
  window.clearTimeout(memoryDoneTimer)
})

function onDocClick(event: MouseEvent) {
  if (!modeOpen.value) return
  if (modeWrap.value && !modeWrap.value.contains(event.target as Node)) {
    modeOpen.value = false
  }
}

function chooseMode(value: AccessMode) {
  modeOpen.value = false
  // 完全访问风险最高：先确认再切换，点错时保留原预设
  if (value === 'full' && accessMode.value !== 'full') {
    fullAccessVisible.value = true
    return
  }
  accessMode.value = value
  localStorage.setItem(ACCESS_KEY, value)
}

function applyFullAccess() {
  accessMode.value = 'full'
  localStorage.setItem(ACCESS_KEY, 'full')
  fullAccessVisible.value = false
}

const canSend = computed(
  () => !!(text.value.trim() || images.value.length || attachments.value.length)
)

// /team 命令提示：未开启协作、缺少目标时提前告知，避免发出后才失败
const TEAM_COMMAND_RE = /^\/(?:team|agent-teams)(?:\s+|$)/i
const teamCommandTip = computed(() => {
  const value = text.value.trim()
  const isCommand = TEAM_COMMAND_RE.test(value)
  if (!isCommand) return ''
  if (!props.teamEnabled) {
    return '多 Agent 协作未开启，请到「设置 → 能力集成 → 多 Agent 协作」开启后再使用 /team'
  }
  const goal = value.replace(/^\/(?:team|agent-teams)\s*/i, '').trim()
  if (!goal) return '请在 /team 后补充协作目标，例如：/team 分析今天的高优先级告警'
  if (props.teamTrigger === 'always') {
    return '当前为自动协作模式，无需 /team 前缀，直接发送目标即可'
  }
  return '发送后由队长拆解任务、成员并行执行，右侧团队面板可查看实时进度'
})

// 需要警示的提示：未开启协作，或只输入了命令没有目标
const teamCommandWarn = computed(() => {
  const value = text.value.trim()
  if (!props.teamEnabled) return true
  return !value.replace(/^\/(?:team|agent-teams)\s*/i, '').trim()
})

const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif']
// 与后端 attachments.MAX_FILE_BYTES 保持一致，提前拦截超大文件
const MAX_FILE_BYTES = 20 * 1024 * 1024

// el-upload 手动管理文件：仅收 png/jpg/webp/gif 图片
function addImageFiles(files: File[]) {
  for (const file of files) {
    if (!IMAGE_TYPES.includes(file.type)) {
      ElMessage.warning('图片仅支持 png / jpg / webp / gif')
      continue
    }
    images.value.push({ file, previewUrl: URL.createObjectURL(file) })
  }
}

function onImageChange(uploadFile: UploadFile) {
  const raw = uploadFile.raw
  if (!raw) return
  addImageFiles([raw])
}

/** 粘贴文件（截图、复制的图片，或从资源管理器复制的 PDF/文档等）：
 *  - 图片 → 待发送图片
 *  - 其他文件 → 待发送附件
 *  有文件时不插入文件名文本，避免污染输入内容
 */
function onPaste(event: ClipboardEvent) {
  const dt = event.clipboardData
  if (!dt) return
  const files: File[] = []
  if (dt.items && dt.items.length) {
    for (const item of dt.items) {
      if (item.kind !== 'file') continue
      const file = item.getAsFile()
      if (file) files.push(file)
    }
  }
  // 部分浏览器只填充 clipboardData.files
  if (!files.length && dt.files && dt.files.length) {
    files.push(...Array.from(dt.files))
  }
  if (!files.length) return
  event.preventDefault()

  const imageFiles = files.filter((f) => IMAGE_TYPES.includes(f.type))
  const otherFiles = files.filter((f) => !IMAGE_TYPES.includes(f.type))
  if (imageFiles.length) addImageFiles(imageFiles)
  const added = addAttachmentFiles(otherFiles)
  if (added) ElMessage.success(`已粘贴 ${added} 个附件`)
}

function onAttachmentChange(uploadFile: UploadFile) {
  const raw = uploadFile.raw
  if (!raw) return
  addAttachmentFiles([raw])
}

/** 附件入列：校验大小 + 同名同大小去重，返回新增数量 */
function addAttachmentFiles(files: File[]): number {
  let added = 0
  for (const file of files) {
    const name = file.name || `粘贴文件-${Date.now()}.bin`
    if (file.size > MAX_FILE_BYTES) {
      ElMessage.warning(`${name} 超过 20MB 限制`)
      continue
    }
    if (attachments.value.some((f) => f.name === name && f.size === file.size)) continue
    attachments.value.push(name === file.name ? file : new File([file], name, { type: file.type }))
    added++
  }
  return added
}

function removeImage(i: number) {
  URL.revokeObjectURL(images.value[i]!.previewUrl)
  images.value.splice(i, 1)
}

function removeAttachment(i: number) {
  attachments.value.splice(i, 1)
}

async function handleSend() {
  if (!canSend.value) return
  const text_ = text.value.trim()
  // /team 命令：未开启协作或缺少目标时直接引导，不发起运行
  if (TEAM_COMMAND_RE.test(text_)) {
    if (!props.teamEnabled) {
      ElMessage.warning('多 Agent 协作未开启，请到「设置 → 能力集成 → 多 Agent 协作」开启后使用')
      return
    }
    if (!text_.replace(/^\/(?:team|agent-teams)\s*/i, '').trim()) {
      ElMessage.warning('请在 /team 后补充协作目标，例如：/team 分析今天的高优先级告警')
      return
    }
  }
  // 只读模式：文件类操作会被后端拦截，发送前先明确提醒
  if (
    assistantMode.value === 'agent' &&
    accessMode.value === 'readonly' &&
    text_ &&
    FILE_ACTION_RE.test(text_) &&
    FILE_TARGET_RE.test(text_)
  ) {
    ElMessage.warning('当前权限预设为「只读」，没有新建 / 修改文件的权限，请切换到「工作区内修改」')
  }
  // Chat 模式下的写任务不再在回车时用关键词弹窗：
  // 由后端 chat-mode-guard 插件让模型自己判断，命中后在消息里给出切换建议
  emit('send', {
    text: text_,
    images: images.value.map((i) => i.file),
    attachments: attachments.value,
    thinking: thinking.value,
    accessMode: accessMode.value,
    mode: assistantMode.value,
    webSearch: webSearch.value && webSearchAvailable.value
  })
  // 发送后清空输入区
  text.value = ''
  images.value.forEach((i) => URL.revokeObjectURL(i.previewUrl))
  images.value = []
  attachments.value = []
}
</script>

<style scoped lang="scss">
.chat-input {
  position: relative;
  z-index: 2;
  flex: none;
  padding: 6px 16px 16px;
  background: transparent;
}

.preview-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.preview-item {
  position: relative;
  width: 64px;
  height: 64px;

  .preview-img {
    width: 64px;
    height: 64px;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
  }

  .remove-icon {
    position: absolute;
    top: -6px;
    right: -6px;
    padding: 2px;
    font-size: 12px;
    cursor: pointer;
    background: #fff;
    border-radius: 50%;
    box-shadow: 0 1px 3px rgb(0 0 0 / 20%);

    &:hover {
      color: #ef4444;
    }
  }
}

.attachment-tag {
  display: inline-flex;
  align-items: center;
}

.composer {
  position: relative;
  padding: 12px 14px 10px;
  background: rgb(255 255 255 / 96%);
  border: 1px solid #e3eaf7;
  border-radius: 16px;
  box-shadow:
    0 1px 2px rgb(15 23 42 / 3%),
    0 8px 28px -12px rgb(53 91 155 / 18%);
  transition: border-color 0.2s, box-shadow 0.2s, background-color 0.2s;

  &.focused {
    background: #fff;
    border-color: rgb(71 120 245 / 48%);
    box-shadow:
      0 0 0 4px rgb(71 120 245 / 10%),
      0 10px 30px -12px rgb(53 91 155 / 22%);
  }
}

:deep(.composer-textarea .el-textarea__inner) {
  padding: 8px 4px;
  font-size: 14px;
  line-height: 1.7;
  color: #1e293b;
  background: transparent;
  box-shadow: none;

  &::placeholder {
    color: #b6c2d1;
  }
}

.composer-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 6px;
}

.composer-tools {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  min-width: 0;

  :deep(.upload-btn) {
    display: inline-flex;
  }
}

.icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 29px;
  height: 29px;
  font-size: 15px;
  color: #6f7f99;
  cursor: pointer;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 9px;
  transition: color 0.16s ease, background-color 0.16s ease, border-color 0.16s ease;

  &:hover {
    color: #4778f5;
    background: #f1f6ff;
    border-color: #e3ecfc;
  }
}

/* 助手模式切换：Chat / Agent */
.assistant-mode {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  margin-right: 2px;
  border: 1px solid #e7edf6;
  border-radius: 999px;
  background: #f7f9fd;

  .assistant-mode-btn {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 10px;
    font-size: 11px;
    line-height: 18px;
    color: #6f7f99;
    cursor: pointer;
    border: 0;
    border-radius: 999px;
    background: transparent;
    transition: all 0.16s ease;

    &:hover {
      color: #4778f5;
    }

    &:disabled {
      color: #b0bcc9;
      cursor: not-allowed;
      opacity: 0.5;
    }

    &:disabled:hover {
      color: #b0bcc9;
    }

    &.active {
      color: #fff;
      background: linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%);
      box-shadow: 0 2px 6px rgb(99 102 241 / 30%);
    }
  }
}

.thinking-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 29px;
  padding: 0 10px;
  margin-right: 2px;
  font-size: 11px;
  font-family: inherit;
  color: #6f7f99;
  cursor: pointer;
  background: #fff;
  border: 1px solid #e7edf6;
  border-radius: 999px;
  transition: color 0.16s ease, background-color 0.16s ease, border-color 0.16s ease,
    box-shadow 0.16s ease;

  .state-dot {
    width: 6px;
    height: 6px;
    background: #c4cfdd;
    border-radius: 50%;
    transition: background-color 0.18s, box-shadow 0.18s;
  }

  &:hover {
    color: #4778f5;
    border-color: rgb(71 120 245 / 28%);
    background: #f8faff;
  }

  &.active {
    color: #3479e8;
    background: #eef4ff;
    border-color: #cbdcff;

    .state-dot {
      background: #3479e8;
      box-shadow: 0 0 0 3px rgb(52 121 232 / 12%);
    }
  }
}

.mode-wrap {
  position: relative;
  display: inline-flex;
  margin-right: 4px;
}

.mode-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 29px;
  padding: 0 10px;
  font-size: 11px;
  font-family: inherit;
  color: #6f7f99;
  cursor: pointer;
  background: #fff;
  border: 1px solid #e7edf6;
  border-radius: 999px;
  transition: color 0.16s ease, background-color 0.16s ease, border-color 0.16s ease;

  .mode-chevron {
    font-size: 11px;
    transition: transform 0.18s;
  }

  .mode-chevron.open {
    transform: rotate(180deg);
  }

  &:hover {
    color: #4778f5;
    border-color: rgb(71 120 245 / 28%);
    background: #f8faff;
  }

  &.mode-readonly {
    color: #b98212;
    border-color: #f3e3c2;
    background: #fffaf0;
  }

  &.mode-workspace {
    color: #3479e8;
    border-color: #cbdcff;
    background: #eef4ff;
  }

  &.mode-full {
    color: #d96b79;
    border-color: #f7dce1;
    background: #fff7f8;
  }
}

.mode-menu {
  position: absolute;
  bottom: calc(100% + 8px);
  left: 0;
  z-index: 30;
  width: 300px;
  padding: 8px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 12px;
  box-shadow: 0 12px 32px rgb(0 0 0 / 14%);

  .mode-menu-title {
    padding: 4px 8px 6px;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.02em;
    color: var(--app-text-3);
  }

  .mode-item {
    display: flex;
    gap: 10px;
    width: 100%;
    padding: 8px;
    text-align: left;
    font-family: inherit;
    cursor: pointer;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 9px;
    transition: background-color 0.16s, border-color 0.16s;

    &:hover {
      background: var(--app-surface-hover);
    }

    &.active {
      background: var(--app-primary-softer);
      border-color: rgb(93 135 255 / 30%);
    }
  }

  .mode-item-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    flex-shrink: 0;
    border-radius: 8px;
  }

  .mode-item-body {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  .mode-item-label {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  .mode-check {
    font-size: 12px;
    color: var(--app-primary);
  }

  .mode-item-desc {
    font-size: 11px;
    line-height: 1.45;
    color: var(--app-text-3);
  }

  .mode-menu-foot {
    margin-top: 6px;
    padding: 7px 8px 2px;
    font-size: 10.5px;
    line-height: 1.5;
    color: var(--app-text-3);
    border-top: 1px dashed var(--app-border);
  }
}

.mode-pop-enter-active,
.mode-pop-leave-active {
  transition: opacity 0.16s ease, transform 0.16s ease;
}

.mode-pop-enter-from,
.mode-pop-leave-to {
  opacity: 0;
  transform: translateY(4px);
}

.composer-hint {
  flex-shrink: 0;
  margin-left: 8px;
  font-size: 11px;
  color: #9aa6b8;
  white-space: nowrap;
}

@media (max-width: 1280px) {
  .composer-hint {
    display: none;
  }
}

.team-command-tip {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin: 0 4px 6px;
  padding: 6px 10px;
  font-size: 11.5px;
  line-height: 1.5;
  color: #1665c0;
  background: rgb(64 158 255 / 8%);
  border-left: 2px solid #409eff;
  border-radius: 4px;

  .el-icon {
    flex-shrink: 0;
    margin-top: 2px;
  }

  &.warn {
    color: #b45309;
    background: rgb(245 158 11 / 10%);
    border-left-color: #f59e0b;
  }
}

.send-btn {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 5px;
  height: 36px;
  padding: 0 16px;
  font-size: 12.5px;
  font-weight: 600;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(110deg, #397cf5 0%, #7655f5 100%);
  border: none;
  border-radius: 10px;
  box-shadow: 0 5px 12px rgb(93 115 245 / 22%);
  transition: box-shadow 0.18s, transform 0.18s, opacity 0.18s;

  /* 停止态：醒目的红色，给用户强烈视觉提示「正在执行可中断」 */
  &.stop-btn {
    background: linear-gradient(135deg, #ef4444 0%, #dc2626 100%);
    box-shadow: 0 2px 10px rgb(220 38 38 / 30%);
    animation: pulse-stop 1.4s ease-in-out infinite;

    &:hover {
      box-shadow: 0 4px 18px rgb(220 38 38 / 45%);
    }

    &:active {
      transform: scale(0.96);
    }
  }

  &:not(:disabled):hover {
    box-shadow: 0 7px 18px rgb(93 115 245 / 32%);
    transform: translateY(-1px);
  }

  &:disabled {
    color: #a8b4c4;
    cursor: not-allowed;
    background: #e8edf5;
    box-shadow: none;
  }
}

@keyframes pulse-stop {
  0%, 100% { box-shadow: 0 2px 10px rgb(220 38 38 / 30%); }
  50% { box-shadow: 0 2px 22px rgb(220 38 38 / 60%); }
}

/* ---------- 输入框内：🧠+ 快捷添加记忆 ---------- */
.memory-add-btn {
  position: relative;
  font-size: 13px;

  .memory-add-emoji {
    font-size: 13px;
    line-height: 1;
  }

  .memory-add-plus {
    position: absolute;
    top: 2px;
    right: 2px;
    display: grid;
    place-items: center;
    width: 10px;
    height: 10px;
    font-size: 9px;
    font-weight: 700;
    line-height: 1;
    color: #fff;
    background: linear-gradient(135deg, #6366f1, #a855f7);
    border-radius: 50%;
  }

  &:hover {
    color: #6d28d9;
    background: rgb(124 58 237 / 8%);
  }
}

.memory-add-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 2px;
}

.memory-add-head {
  display: flex;
  gap: 9px;
  align-items: center;
}

.memory-add-orb {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 32px;
  height: 32px;
  font-size: 16px;
  background: linear-gradient(135deg, rgb(99 102 241 / 14%), rgb(168 85 247 / 12%));
  border-radius: 10px;
}

.memory-add-copy {
  display: flex;
  flex-direction: column;
  gap: 1px;

  strong {
    font-size: 13px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  small {
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.memory-add-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 2px;

  button {
    height: 28px;
    padding: 0 14px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    border-radius: 8px;
    transition: all 0.16s ease;
  }

  .memory-cancel {
    color: var(--app-text-2);
    background: transparent;
    border: 1px solid var(--app-border);

    &:hover {
      background: var(--app-surface-soft);
    }
  }

  .memory-save {
    color: #fff;
    background: linear-gradient(135deg, #6366f1, #a855f7);
    border: none;
    box-shadow: 0 6px 14px rgb(99 102 241 / 24%);

    &:disabled {
      cursor: not-allowed;
      opacity: 0.5;
      box-shadow: none;
    }
  }
}

.memory-add-hint {
  margin: 0;
  font-size: 10px;
  color: var(--app-text-3);
  text-align: center;
}

.memory-add-success {
  display: flex;
  gap: 5px;
  align-items: center;
  justify-content: center;
  padding: 5px 8px;
  font-size: 11px;
  font-weight: 600;
  color: #047857;
  background: rgb(16 185 129 / 10%);
  border-radius: 8px;
  animation: memory-success-in 0.24s ease;

  span {
    display: grid;
    place-items: center;
    width: 14px;
    height: 14px;
    font-size: 9px;
    color: #fff;
    background: #10b981;
    border-radius: 50%;
  }
}

@keyframes memory-success-in {
  from {
    opacity: 0;
    transform: translateY(3px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

:global(.memory-add-popper.el-popover) {
  padding: 12px 13px;
  border: 1px solid rgb(99 102 241 / 16%);
  border-radius: 14px;
  box-shadow: 0 16px 38px rgb(15 23 42 / 14%);
}
</style>

<style lang="scss">
/* ---------------- 完全访问确认弹窗 ----------------
   弹窗通过 Teleport 挂到 body，作用域样式无法命中，需非 scoped 样式块；
   注意不要在 :global() 内写嵌套选择器，当前构建链路会丢失嵌套规则。 */
.full-access-dialog {
  overflow: hidden;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 18px;
  box-shadow: 0 24px 64px rgb(15 23 42 / 22%);

  .el-dialog__header {
    display: none;
  }

  .el-dialog__body {
    padding: 22px 24px 20px;
  }

  .fa-hero {
    display: flex;
    gap: 14px;
    align-items: flex-start;
  }

  .fa-icon {
    display: inline-flex;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    font-size: 22px;
    color: #f56c6c;
    background: linear-gradient(135deg, rgb(245 108 108 / 24%), rgb(245 108 108 / 8%));
    border-radius: 13px;
    box-shadow: inset 0 0 0 1px rgb(245 108 108 / 26%);
  }

  .fa-copy {
    min-width: 0;

    h3 {
      margin: 0 0 4px;
      font-size: 16px;
      font-weight: 650;
      color: var(--app-text-1);
    }

    p {
      margin: 0;
      font-size: 12.5px;
      line-height: 1.6;
      color: var(--app-text-3);
    }
  }

  .fa-risks {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px 14px;
    margin: 16px 0 0;
    list-style: none;
    background: rgb(245 108 108 / 6%);
    border: 1px solid rgb(245 108 108 / 16%);
    border-radius: 12px;

    li {
      display: flex;
      gap: 8px;
      align-items: flex-start;
      font-size: 12.5px;
      line-height: 1.55;
      color: var(--app-text-2);
    }

    .dot {
      flex-shrink: 0;
      width: 5px;
      height: 5px;
      margin-top: 7px;
      background: #f56c6c;
      border-radius: 50%;
    }
  }

  .fa-note {
    margin-top: 12px;
    font-size: 11.5px;
    line-height: 1.55;
    color: var(--app-text-3);
  }

  .fa-actions {
    display: flex;
    justify-content: flex-end;
    gap: 10px;
    margin-top: 20px;

    .el-button {
      padding: 9px 16px;
      font-weight: 600;
      border-radius: 10px;
    }

    .el-button--danger {
      background: linear-gradient(135deg, #f56c6c, #e04848);
      border: none;
      box-shadow: 0 6px 16px rgb(245 108 108 / 28%);
    }
  }
}
</style>
