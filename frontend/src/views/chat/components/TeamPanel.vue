<template>
  <div v-if="team" class="team-panel" :class="[`phase-${team.phase}`, { collapsed }]">
    <!-- 折叠态：只显示一行摘要 -->
    <div class="panel-head" @click="$emit('toggle')">
      <div class="head-left">
        <span class="team-badge">
          <el-icon><Share /></el-icon>
        </span>
        <div class="head-title">
          <strong>{{ team.team_name || '多 Agent 协作' }}</strong>
          <small>
            <span class="phase-dot" />
            {{ phaseText }}
            <span
              v-if="collapsed && team.verdict === 'fail'"
              class="gate-dot"
              title="门禁未通过"
            />
          </small>
        </div>
      </div>
      <div class="head-right">
        <span v-if="team.verdict" class="gate-badge" :class="team.verdict" @click.stop>
          <el-tooltip placement="bottom" effect="dark" :content="gateTooltip">
            <span class="gate-badge-inner">
              <el-icon>
                <CircleCheck v-if="team.verdict === 'pass'" />
                <WarningFilled v-else />
              </el-icon>
              {{ team.verdict === 'pass' ? '门禁通过' : '门禁未通过' }}
            </span>
          </el-tooltip>
        </span>
        <el-tooltip content="在团队协作中查看" placement="bottom">
          <button type="button" class="board-icon-btn" @click.stop="openBoard">
            <el-icon><Promotion /></el-icon>
          </button>
        </el-tooltip>
        <span class="progress-inline">
          <span>{{ completedCount }}/{{ renderTasks.length }}</span>
          <div class="progress-track">
            <div class="progress-fill" :style="{ width: `${progressPercent}%` }" />
          </div>
        </span>
        <span v-if="team.duration_ms" class="duration">{{ formatDuration(team.duration_ms) }}</span>
        <el-icon class="toggle-icon" :class="{ rotated: collapsed }">
          <ArrowDown />
        </el-icon>
      </div>
    </div>

    <transition name="panel-expand">
      <div v-if="!collapsed" class="panel-body">
        <!-- 阶段时间线 -->
        <div class="timeline">
          <div
            v-for="(step, idx) in TIMELINE_STEPS"
            :key="step.key"
            class="tl-step"
            :class="stepStatus(step.key)"
          >
            <div class="tl-node">
              <el-icon v-if="stepStatus(step.key) === 'done'"><Check /></el-icon>
              <el-icon v-else-if="stepStatus(step.key) === 'active'" class="spin"><Loading /></el-icon>
              <span v-else>{{ idx + 1 }}</span>
            </div>
            <div class="tl-label">{{ step.label }}</div>
            <div class="tl-sub">{{ step.sub }}</div>
            <div v-if="idx < TIMELINE_STEPS.length - 1" class="tl-connector" />
          </div>
        </div>

        <!-- 目标 -->
        <div class="goal-row">
          <el-icon><Aim /></el-icon>
          <span>{{ team.goal }}</span>
          <span v-if="team.plan_warning" class="plan-warning" :title="team.plan_warning">
            <el-icon><WarningFilled /></el-icon>
            {{ team.plan_warning }}
          </span>
          <span class="plan-badge" :class="team.plan_source">
            {{
              team.plan_source === 'model'
                ? '模型规划'
                : team.plan_source === 'fast'
                  ? '快速规划'
                  : '模板规划'
            }}
          </span>
        </div>

        <!-- 成员 -->
        <div class="section-head">
          <el-icon><User /></el-icon><span>团队成员</span>
        </div>
        <div class="member-strip">
          <el-popover
            v-for="member in team.members"
            :key="member.name"
            trigger="hover"
            placement="bottom-start"
            :width="760"
            :show-arrow="false"
            :popper-style="{
              padding: '18px 20px',
              borderRadius: '14px',
              maxWidth: 'calc(100vw - 32px)',
              maxHeight: 'calc(100vh - 48px)'
            }"
          >
            <template #reference>
              <div
                class="member-card clickable"
                :class="member.status"
                title="点击进入成员会话"
                @click="openMemberSession(member)"
              >
                <div class="avatar">{{ member.name.slice(0, 1) }}</div>
                <div class="member-info">
                  <div class="member-top">
                    <strong>{{ member.name }}</strong>
                    <span class="member-status">
                      <i class="status-dot" :class="member.status" />
                      {{ memberStatusText(member.status) }}
                    </span>
                  </div>
                  <small class="member-role">{{ member.role || '团队成员' }}</small>
                  <div
                    v-if="member.status === 'working' && (member.live || member.output)"
                    class="member-live"
                  >
                    {{ livePreview(member) }}
                  </div>
                </div>
              </div>
            </template>
            <div class="member-detail">
              <div class="member-detail-head">
                <div class="md-avatar">{{ member.name.slice(0, 1) }}</div>
                <div class="md-identity">
                  <strong>{{ member.name }}</strong>
                  <small>{{ member.role || '团队成员' }}</small>
                </div>
                <span class="member-status">
                  <i class="status-dot" :class="member.status" />
                  {{ memberStatusText(member.status) }}
                </span>
              </div>
              <div class="member-detail-cards">
                <div class="md-card">
                  <span class="md-key">模型</span>
                  <span class="md-val" :title="member.model || '默认模型'">
                    {{ member.model || '默认模型' }}
                  </span>
                </div>
                <div class="md-card">
                  <span class="md-key">模型来源</span>
                  <span class="md-val" :title="member.model_reason || modelModeText(member.model_mode)">
                    {{ modelModeText(member.model_mode) }}
                  </span>
                </div>
                <div class="md-card">
                  <span class="md-key">当前任务</span>
                  <span class="md-val">{{ member.task_id || '—' }}</span>
                </div>
                <div class="md-card">
                  <span class="md-key">角色</span>
                  <span class="md-val" :title="member.role || '团队成员'">
                    {{ member.role || '团队成员' }}
                  </span>
                </div>
                <div class="md-card">
                  <span class="md-key">状态</span>
                  <span class="md-val">{{ memberStatusText(member.status) }}</span>
                </div>
              </div>
              <div v-if="member.failover && member.failover.length" class="member-failover">
                <div class="member-detail-title"><span>模型故障切换</span></div>
                <ol class="failover-list">
                  <li
                    v-for="(item, idx) in member.failover"
                    :key="idx"
                    :class="item.outcome"
                  >
                    <span class="fo-model">{{ item.label || item.model }}</span>
                    <span class="fo-kind">
                      {{ item.outcome === 'success' ? '成功' : failoverKindText(item.kind) }}
                    </span>
                    <span v-if="item.reason" class="fo-reason">{{ item.reason }}</span>
                  </li>
                </ol>
              </div>
              <div class="member-detail-title">
                <span>完整产出</span>
                <span v-if="memberOutputLength(member)" class="md-count">
                  {{ memberOutputLength(member) }} 字
                </span>
              </div>
              <pre class="member-detail-output">{{ memberOutput(member) }}</pre>
              <button type="button" class="md-open-btn" @click="openMemberSession(member)">
                <el-icon><ChatDotRound /></el-icon>
                <span>进入成员会话</span>
              </button>
            </div>
          </el-popover>
        </div>

        <!-- 任务 DAG -->
        <div class="section-head">
          <el-icon><List /></el-icon>
          <span>任务流</span>
          <span class="section-meta">
            完成 {{ completedCount }} / {{ renderTasks.length }}
          </span>
        </div>
        <div class="dag-wrap">
          <div ref="dagCanvas" class="dag-canvas" :class="{ stacked }">
            <!-- 依赖连线：按卡片实际位置绘制贝塞尔曲线，悬停时高亮上下游链路 -->
            <svg
              v-if="!stacked && dagEdges.length"
              class="dag-edges"
              :width="dagSize.width"
              :height="dagSize.height"
              :viewBox="`0 0 ${dagSize.width} ${dagSize.height}`"
              aria-hidden="true"
            >
              <defs>
                <marker
                  id="team-dag-arrow"
                  viewBox="0 0 10 10"
                  refX="9"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path class="arrow-head" d="M0 0 L10 5 L0 10 z" />
                </marker>
                <marker
                  id="team-dag-arrow-active"
                  viewBox="0 0 10 10"
                  refX="9"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path class="arrow-head-active" d="M0 0 L10 5 L0 10 z" />
                </marker>
              </defs>
              <path
                v-for="edge in dagEdges"
                :key="edge.key"
                :d="edge.path"
                class="dag-edge"
                :class="edgeClass(edge)"
                :marker-end="edgeActive(edge) ? 'url(#team-dag-arrow-active)' : 'url(#team-dag-arrow)'"
              />
            </svg>
            <template v-for="(level, levelIndex) in taskLevels" :key="levelIndex">
              <div class="dag-level">
                <div
                  v-for="task in level"
                  :key="task.id"
                  class="task-card"
                  :data-task-id="task.id"
                  :class="[
                    task.status,
                    {
                      expanded: expandedTasks.has(task.id),
                      'stage-verification': task.stage === 'verification',
                      'stage-review': task.stage === 'review',
                      'stage-summary': task.stage === 'summary',
                      dimmed: Boolean(relatedTaskIds && !relatedTaskIds.has(task.id))
                    }
                  ]"
                  @mouseenter="hoveredTaskId = task.id"
                  @mouseleave="hoveredTaskId = ''"
                  @click="toggleTask(task.id)"
                >
                  <div class="task-head">
                    <span class="task-head-left">
                      <span class="task-id">{{ task.id }}</span>
                      <span
                        v-if="stageText(task.stage)"
                        class="stage-tag"
                        :class="task.stage"
                      >
                        {{ stageText(task.stage) }}
                      </span>
                    </span>
                    <span class="task-status" :class="task.status">
                      <el-icon v-if="task.status === 'in_progress'" class="spin"><Loading /></el-icon>
                      <el-icon v-else-if="task.status === 'completed'"><CircleCheck /></el-icon>
                      <el-icon v-else-if="task.status === 'failed' || task.status === 'skipped'">
                        <CircleClose />
                      </el-icon>
                      <el-icon v-else><Clock /></el-icon>
                      {{ taskStatusText(task.status) }}
                    </span>
                  </div>
                  <div class="task-subject">{{ task.subject }}</div>
                  <div class="task-meta">
                    <span class="assignee">
                      <el-icon><User /></el-icon>
                      {{ task.assignee }}
                    </span>
                    <span v-if="task.dependencies.length" class="deps">
                      依赖 {{ task.dependencies.join('、') }}
                    </span>
                    <span v-if="task.duration_ms" class="task-time">
                      {{ formatDuration(task.duration_ms) }}
                    </span>
                  </div>
                  <div v-if="expandedTasks.has(task.id)" class="task-result" @click.stop>
                    <pre v-if="task.result_preview">{{ task.result_preview }}</pre>
                    <p v-else-if="task.error" class="task-error">{{ task.error }}</p>
                    <p v-else class="task-empty">暂无产出</p>
                  </div>
                </div>
              </div>
              <div v-if="levelIndex < taskLevels.length - 1" class="dag-gap">
                <el-icon v-if="stacked" class="gap-arrow"><ArrowDown /></el-icon>
              </div>
            </template>
          </div>
        </div>

        <!-- 完成总结 -->
        <div v-if="team.phase === 'completed' || team.phase === 'failed'" class="summary-banner" :class="team.phase">
          <div class="summary-left">
            <el-icon v-if="team.phase === 'completed'"><CircleCheck /></el-icon>
            <el-icon v-else><CircleClose /></el-icon>
            <strong>
              {{ team.phase === 'completed' ? '协作完成' : '协作中断' }}
            </strong>
          </div>
          <div class="summary-stats">
            <span class="stat ok">{{ statCounts.completed }} 完成</span>
            <span v-if="statCounts.failed" class="stat err">{{ statCounts.failed }} 失败</span>
            <span v-if="statCounts.skipped" class="stat warn">{{ statCounts.skipped }} 跳过</span>
            <span class="stat total">{{ formatDuration(team.duration_ms) }}</span>
          </div>
        </div>

        <!-- 跳转团队协作看板 -->
        <div class="board-entry">
          <button type="button" class="board-btn" @click.stop="openBoard">
            <el-icon><Promotion /></el-icon>
            <span>在团队协作中查看</span>
            <el-icon class="board-btn-arrow"><Right /></el-icon>
          </button>
        </div>
      </div>
    </transition>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  Aim,
  ArrowDown,
  ChatDotRound,
  Check,
  CircleCheck,
  CircleClose,
  Clock,
  List,
  Loading,
  Promotion,
  Right,
  Share,
  User,
  WarningFilled
} from '@element-plus/icons-vue'
import type {
  AgentTeamMember,
  AgentTeamState,
  AgentTeamTask,
  AgentTeamTaskStatus
} from '@/types'

const props = defineProps<{
  team: AgentTeamState | null
  collapsed: boolean
}>()

const emit = defineEmits<{ toggle: []; 'open-board': [teamId: string] }>()

const router = useRouter()

const STAGE_TEXT: Record<string, string> = {
  analysis: '需求分析',
  implementation: '实现',
  verification: '验证',
  review: '审查',
  integration: '集成',
  work: '执行',
  summary: '汇总'
}

const TIMELINE_STEPS = [
  { key: 'planning', label: '规划', sub: '队长拆解目标' },
  { key: 'executing', label: '执行', sub: '成员并行处理' },
  { key: 'synthesizing', label: '汇总', sub: '队长流式输出' },
  { key: 'completed', label: '完成', sub: '产出最终答案' }
] as const

const expandedTasks = ref<Set<string>>(new Set())

const phaseText = computed(() => {
  const map: Record<string, string> = {
    planning: '规划中',
    executing: '执行中',
    synthesizing: '汇总中',
    completed: '已完成',
    failed: '执行失败'
  }
  return map[props.team?.phase || ''] || '准备中'
})

/**
 * 展示用任务列表：在真实任务之外，按阶段补充「汇总」虚拟节点。
 * 汇总由队长流式完成，后端不落任务记录，若不补充会出现“任务全部完成但仍在汇总中”的割裂感。
 */
const renderTasks = computed<AgentTeamTask[]>(() => {
  const tasks = props.team?.tasks || []
  if (!tasks.length) return tasks

  const phase = props.team?.phase || ''
  const status = props.team?.status || 'running'
  const allDone = tasks.every((task) => task.status === 'completed')

  let summaryStatus: AgentTeamTaskStatus | null = null
  if (phase === 'synthesizing') {
    summaryStatus = 'in_progress'
  } else if (phase === 'completed' || status === 'completed') {
    summaryStatus = 'completed'
  } else if (phase === 'failed' && allDone) {
    // 任务全部完成仍失败，说明失败发生在汇总阶段
    summaryStatus = 'failed'
  }
  if (!summaryStatus) return tasks

  // 汇总节点依赖所有叶子任务，保证在 DAG 中位于最末层
  const depended = new Set<string>()
  for (const task of tasks) {
    for (const dep of task.dependencies) depended.add(dep)
  }
  const leaves = tasks.filter((task) => !depended.has(task.id)).map((task) => task.id)

  const summary: AgentTeamTask = {
    id: 'summary',
    subject: '汇总团队产出，生成最终答复',
    assignee: '队长',
    dependencies: leaves,
    status: summaryStatus,
    result_preview:
      summaryStatus === 'completed'
        ? '已汇总成员产出并生成最终答复，详见对话内容'
        : summaryStatus === 'in_progress'
          ? '正在汇总成员产出，生成最终答复…'
          : '',
    error: summaryStatus === 'failed' ? '汇总阶段中断，未生成最终答复' : '',
    duration_ms: null,
    stage: 'summary'
  }
  return [...tasks, summary]
})

const completedCount = computed(
  () => renderTasks.value.filter((task) => task.status === 'completed').length
)

const progressPercent = computed(() => {
  const total = renderTasks.value.length
  if (!total) return 0
  return Math.round((completedCount.value / total) * 100)
})

const statCounts = computed(() => {
  const tasks = renderTasks.value
  return {
    completed: tasks.filter((t) => t.status === 'completed').length,
    failed: tasks.filter((t) => t.status === 'failed').length,
    skipped: tasks.filter((t) => t.status === 'skipped').length,
    pending: tasks.filter((t) => t.status === 'pending').length
  }
})

const gateFailureItems = computed(() => {
  const ids = props.team?.gate_failures || []
  const tasks = props.team?.tasks || []
  return ids.map((id) => {
    const task = tasks.find((item) => item.id === id)
    return { id, subject: task?.subject || '未知任务' }
  })
})

const gateTooltip = computed(() => {
  if (props.team?.verdict === 'pass') return '所有验证 / 审查任务均已通过'
  if (!gateFailureItems.value.length) return '验证 / 审查任务未通过'
  return gateFailureItems.value.map((item) => `${item.id} · ${item.subject}`).join('；')
})

const taskLevels = computed<AgentTeamTask[][]>(() => {
  const tasks = renderTasks.value
  const byId = new Map(tasks.map((task) => [task.id, task]))
  const memo = new Map<string, number>()

  const levelOf = (id: string, visiting = new Set<string>()): number => {
    const cached = memo.get(id)
    if (cached !== undefined) return cached
    if (visiting.has(id)) return 0
    const task = byId.get(id)
    if (!task) return 0
    visiting.add(id)
    const deps = task.dependencies.filter((dep) => byId.has(dep))
    const level = deps.length ? Math.max(...deps.map((dep) => levelOf(dep, visiting))) + 1 : 0
    visiting.delete(id)
    memo.set(id, level)
    return level
  }

  const groups: AgentTeamTask[][] = []
  for (const task of tasks) {
    const level = levelOf(task.id)
    if (!groups[level]) groups[level] = []
    groups[level].push(task)
  }
  return groups.filter((group) => group && group.length > 0)
})

interface DagEdge {
  key: string
  from: string
  to: string
  path: string
}

const dagCanvas = ref<HTMLElement | null>(null)
const dagSize = ref({ width: 0, height: 0 })
const dagEdges = ref<DagEdge[]>([])
const stacked = ref(false)
const hoveredTaskId = ref('')
let dagObserver: ResizeObserver | null = null

/** 悬停任务时高亮它的完整上下游链路（祖先 + 后代）。 */
const relatedTaskIds = computed<Set<string> | null>(() => {
  const start = hoveredTaskId.value
  const tasks = renderTasks.value
  if (!start || !tasks.length) return null
  const byId = new Map(tasks.map((task) => [task.id, task]))
  const parents = new Map<string, string[]>()
  const children = new Map<string, string[]>()
  for (const task of tasks) {
    const deps = task.dependencies.filter((dep) => byId.has(dep) && dep !== task.id)
    parents.set(task.id, deps)
    children.set(task.id, [])
  }
  for (const [id, deps] of parents) {
    for (const dep of deps) children.get(dep)?.push(id)
  }
  const related = new Set<string>([start])
  const walk = (next: (id: string) => string[]) => {
    const stack = [start]
    while (stack.length) {
      const current = stack.pop() as string
      for (const id of next(current)) {
        if (!related.has(id)) {
          related.add(id)
          stack.push(id)
        }
      }
    }
  }
  walk((id) => parents.get(id) || [])
  walk((id) => children.get(id) || [])
  return related
})

function edgeActive(edge: DagEdge): boolean {
  const related = relatedTaskIds.value
  if (!related) return false
  return related.has(edge.from) && related.has(edge.to)
}

function edgeClass(edge: DagEdge): Record<string, boolean> {
  if (!relatedTaskIds.value) return {}
  const active = edgeActive(edge)
  return { active, muted: !active }
}

/** 按卡片真实位置绘制连线；容器过窄时改为纵向堆叠，不画横向连线。 */
function measureDag() {
  const canvas = dagCanvas.value
  if (!canvas) return
  stacked.value = canvas.clientWidth < 640
  const base = canvas.getBoundingClientRect()
  const cards = new Map<string, DOMRect>()
  canvas.querySelectorAll<HTMLElement>('.task-card[data-task-id]').forEach((el) => {
    const id = el.dataset.taskId
    if (id) cards.set(id, el.getBoundingClientRect())
  })
  const edges: DagEdge[] = []
  if (!stacked.value) {
    for (const task of renderTasks.value) {
      const to = cards.get(task.id)
      if (!to) continue
      for (const dep of task.dependencies) {
        const from = cards.get(dep)
        if (!from) continue
        const x1 = from.right - base.left
        const y1 = from.top - base.top + from.height / 2
        const x2 = to.left - base.left - 7
        const y2 = to.top - base.top + to.height / 2
        const dx = Math.max(26, (x2 - x1) / 2)
        edges.push({
          key: `${dep}->${task.id}`,
          from: dep,
          to: task.id,
          path: `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`
        })
      }
    }
  }
  dagSize.value = { width: canvas.offsetWidth, height: canvas.offsetHeight }
  dagEdges.value = edges
}

watch(
  () => [props.team?.tasks, props.team?.phase, props.team?.status, expandedTasks.value] as const,
  async () => {
    await nextTick()
    measureDag()
  },
  { deep: true }
)

watch(dagCanvas, (el) => {
  dagObserver?.disconnect()
  dagObserver = null
  if (!el || typeof ResizeObserver === 'undefined') return
  dagObserver = new ResizeObserver(() => measureDag())
  dagObserver.observe(el)
  measureDag()
})

onBeforeUnmount(() => {
  dagObserver?.disconnect()
  dagObserver = null
})

function stepStatus(key: string): 'done' | 'active' | 'pending' {
  const phase = props.team?.phase || ''
  // 已完成：所有阶段（含“完成”节点）都是 done，避免最后一个节点一直转圈
  if (phase === 'completed' || props.team?.status === 'completed') return 'done'
  // 失败时，把失败阶段之前都算 done
  if (phase === 'failed') {
    const order = ['planning', 'executing', 'synthesizing', 'completed']
    const idx = order.indexOf(key)
    // 任务全部完成仍失败：失败发生在汇总阶段，规划 / 执行阶段已完成
    const allTasksDone =
      (props.team?.tasks?.length || 0) > 0 &&
      props.team!.tasks.every((task) => task.status === 'completed')
    if (allTasksDone) return idx <= order.indexOf('executing') ? 'done' : 'pending'
    // 找到当前阶段之前的都算 done
    return idx < order.indexOf('executing') ? 'done' : 'pending'
  }
  const order = ['planning', 'executing', 'synthesizing', 'completed']
  const currentIdx = order.indexOf(phase)
  const stepIdx = order.indexOf(key)
  if (stepIdx < currentIdx) return 'done'
  if (stepIdx === currentIdx) return 'active'
  return 'pending'
}

function memberStatusText(status: AgentTeamMember['status']): string {
  const map: Record<AgentTeamMember['status'], string> = {
    idle: '待命',
    working: '执行中',
    completed: '已完成',
    error: '失败'
  }
  return map[status] || status
}

/** 成员模型来源：继承团队模型 / 独立指定 / 智能路由 */
function modelModeText(mode?: string): string {
  if (mode === 'explicit') return '独立指定'
  if (mode === 'route') return '智能路由'
  return '继承团队模型'
}

/** 故障切换原因的中文展示 */
function failoverKindText(kind?: string): string {
  const map: Record<string, string> = {
    timeout: '超时',
    connection: '连接失败',
    rate_limit: '限流',
    server: '服务异常',
    auth: '鉴权失败',
    not_found: '模型不存在',
    context_overflow: '上下文超限',
    bad_request: '请求参数错误',
    unknown: '调用失败'
  }
  return map[kind || ''] || '调用失败'
}

function taskStatusText(status: AgentTeamTaskStatus): string {
  const map: Record<AgentTeamTaskStatus, string> = {
    pending: '等待依赖',
    in_progress: '执行中',
    completed: '完成',
    failed: '失败',
    skipped: '已跳过'
  }
  return map[status] || status
}

function stageText(stage?: string): string {
  if (!stage) return ''
  return STAGE_TEXT[stage] || ''
}

/** 成员完整产出的原始文本（已产出优先，其次流式文本） */
function memberOutputText(member: AgentTeamMember): string {
  return (member.output || member.live || '').trim()
}

function memberOutputLength(member: AgentTeamMember): number {
  return memberOutputText(member).length
}

function memberOutput(member: AgentTeamMember): string {
  const text = memberOutputText(member)
  if (!text) return '暂无产出'
  // 成员产出可能较长，保留足够篇幅展示细节，仅在极端情况下截断
  const MAX_LENGTH = 30000
  if (text.length <= MAX_LENGTH) return text
  return `${text.slice(0, MAX_LENGTH)}\n…（内容过长，已截断，剩余 ${text.length - MAX_LENGTH} 字）`
}

function openBoard() {
  const id = props.team?.team_id
  if (id) emit('open-board', id)
}

/** 打开成员自己的会话回放页（任务提示 + 执行过程 + 完整产出） */
function openMemberSession(member: AgentTeamMember) {
  const teamId = props.team?.team_id
  if (!teamId || !member.name) return
  router.push({
    name: 'AgentTeamMemberSession',
    params: { teamId, memberName: member.name }
  })
}

function livePreview(member: AgentTeamMember): string {
  const src = member.live || member.output || ''
  const text = src.replace(/\s+/g, ' ').trim()
  if (!text) return '正在思考…'
  return text.length > 140 ? `…${text.slice(-140)}` : text
}

function formatDuration(ms: number | null): string {
  if (!ms) return ''
  if (ms < 1000) return `${ms}ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`
  const m = Math.floor(ms / 60000)
  const s = Math.round((ms % 60000) / 1000)
  return `${m}m ${s}s`
}

function toggleTask(taskId: string) {
  const next = new Set(expandedTasks.value)
  if (next.has(taskId)) {
    next.delete(taskId)
  } else {
    next.add(taskId)
  }
  expandedTasks.value = next
}
</script>

<style scoped lang="scss">
.team-panel {
  margin: 0 0 10px;
  overflow: hidden;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
  box-shadow: 0 1px 2px rgb(15 23 42 / 4%);
}

/* ===== 折叠态 head ===== */
.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 12px;
  cursor: pointer;
  user-select: none;
  transition: background 0.16s ease;

  &:hover {
    background: var(--app-surface-soft);
  }
}

.head-left {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.team-badge {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  color: #5b4cf0;
  background: rgb(91 76 240 / 10%);
  border-radius: 7px;
}

.head-title {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;

  strong {
    font-size: 12.5px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  small {
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.phase-dot {
  width: 5px;
  height: 5px;
  background: #94a3b8;
  border-radius: 50%;
}

.phase-executing .phase-dot,
.phase-planning .phase-dot,
.phase-synthesizing .phase-dot {
  background: #5b4cf0;
  animation: pulse 1.4s ease-in-out infinite;
}

.phase-completed .phase-dot {
  background: #16a34a;
}

.phase-failed .phase-dot {
  background: #ef4444;
}

/* 折叠态门禁未通过：标题行红点，避免漏看 */
.gate-dot {
  width: 6px;
  height: 6px;
  background: #ef4444;
  border-radius: 50%;
  animation: pulse 1.4s ease-in-out infinite;
}

.gate-badge-inner {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 7px;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
  white-space: nowrap;
  border-radius: 999px;
  cursor: default;
}

.gate-badge {
  display: inline-flex;
  flex: 0 0 auto;

  &.pass .gate-badge-inner {
    color: #15803d;
    background: rgb(22 163 74 / 12%);
  }

  &.fail .gate-badge-inner {
    color: #b42318;
    background: rgb(239 68 68 / 12%);
    border: 1px solid rgb(239 68 68 / 22%);
  }
}

.board-icon-btn {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  padding: 0;
  font-size: 12px;
  color: #5b4cf0;
  cursor: pointer;
  background: rgb(91 76 240 / 8%);
  border: 0;
  border-radius: 6px;
  transition: background 0.16s ease, color 0.16s ease;

  &:hover {
    color: #fff;
    background: #5b4cf0;
  }
}

.head-right {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 10px;
}

.progress-inline {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10.5px;
  color: var(--app-text-3);
}

.progress-track {
  width: 72px;
  height: 4px;
  overflow: hidden;
  background: var(--app-surface-soft);
  border-radius: 999px;
}

.progress-fill {
  height: 100%;
  background: linear-gradient(90deg, #5b4cf0, #8b7cf6);
  border-radius: inherit;
  transition: width 0.35s ease;
}

.duration {
  font-size: 10.5px;
  color: var(--app-text-3);
}

.toggle-icon {
  font-size: 13px;
  color: var(--app-text-3);
  transition: transform 0.2s ease;

  &.rotated {
    transform: rotate(-90deg);
  }
}

/* ===== 主体 ===== */
.panel-body {
  /* 面板在消息流上方是自然高度，内容过高会把消息区挤没且自身被裁切：
     这里给主体限定高度并允许内部滚动，保证任务流 / 成员 / 产出都能看到 */
  max-height: min(64vh, 680px);
  padding: 0 12px 12px;
  overflow-y: auto;
  overscroll-behavior: contain;
  border-top: 1px dashed var(--app-border);
  scrollbar-width: thin;

  &::-webkit-scrollbar {
    width: 6px;
  }

  &::-webkit-scrollbar-thumb {
    background: rgb(148 163 184 / 40%);
    border-radius: 3px;
  }
}

/* ===== 时间线 ===== */
.timeline {
  display: flex;
  gap: 0;
  padding: 12px 0;
  margin-bottom: 4px;
  overflow-x: auto;
}

.tl-step {
  position: relative;
  display: flex;
  flex: 0 0 auto;
  flex-direction: column;
  align-items: center;
  width: 108px;
  padding: 0 6px;
  text-align: center;

  &.done .tl-node {
    color: #fff;
    background: #16a34a;
    border-color: #16a34a;
  }

  &.active .tl-node {
    color: #fff;
    background: #5b4cf0;
    border-color: #5b4cf0;
    box-shadow: 0 0 0 3px rgb(91 76 240 / 20%);
  }

  &.pending .tl-node {
    color: var(--app-text-3);
    background: var(--app-surface-soft);
    border-color: var(--app-border);
  }

  &.done .tl-label,
  &.active .tl-label {
    color: var(--app-text-1);
  }

  &.pending .tl-label,
  &.pending .tl-sub {
    color: var(--app-text-3);
  }
}

.tl-node {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  font-size: 11px;
  font-weight: 700;
  border: 2px solid transparent;
  border-radius: 50%;
  transition: background 0.2s ease, box-shadow 0.2s ease;
}

.tl-label {
  margin-top: 5px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--app-text-1);
}

.tl-sub {
  margin-top: 1px;
  font-size: 10px;
  color: var(--app-text-3);
}

.tl-connector {
  position: absolute;
  top: 13px;
  left: calc(100% - 2px);
  width: calc(100% - 4px);
  height: 2px;
  background: var(--app-border);
}

/* ===== 目标行 ===== */
.goal-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 9px 0;
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--app-text-2);
  border-top: 1px dashed var(--app-border);

  .el-icon {
    flex: 0 0 auto;
    margin-top: 2px;
    color: #5b4cf0;
  }
}

.plan-warning {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
  max-width: 46%;
  padding: 1px 7px;
  overflow: hidden;
  font-size: 10.5px;
  color: #b45309;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: rgb(245 158 11 / 10%);
  border-radius: 999px;
}

.plan-badge {
  padding: 1px 8px;
  font-size: 10px;
  margin-left: auto;
  border-radius: 999px;

  &.model {
    color: #5b4cf0;
    background: rgb(91 76 240 / 10%);
  }

  &.template {
    color: #0f766e;
    background: rgb(13 148 136 / 10%);
  }

  &.fast {
    color: #b45309;
    background: rgb(245 158 11 / 12%);
  }
}

/* ===== 区块标题 ===== */
.section-head {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 0 6px;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--app-text-2);

  .el-icon {
    font-size: 13px;
    color: #5b4cf0;
  }
}

.section-meta {
  margin-left: auto;
  font-size: 10.5px;
  font-weight: 400;
  color: var(--app-text-3);
}

/* ===== 成员 ===== */
.member-strip {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 8px;
}

.member-card {
  display: flex;
  gap: 8px;
  padding: 8px 9px;
  background: var(--app-surface-soft);
  border: 1px solid transparent;
  border-radius: var(--app-radius-sm);
  transition: border-color 0.16s ease;

  &.working {
    background: rgb(91 76 240 / 5%);
    border-color: rgb(91 76 240 / 22%);
  }

  &.completed {
    border-color: rgb(22 163 74 / 30%);
  }

  &.error {
    border-color: rgb(239 68 68 / 30%);
  }

  &.clickable {
    cursor: pointer;

    &:hover {
      border-color: rgb(91 76 240 / 35%);
      box-shadow: 0 1px 6px rgb(15 23 42 / 8%);
    }
  }
}

/* 成员详情（el-popover 内容，随组件作用域生效） */
.member-detail {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: calc(100vh - 120px);
  padding-right: 2px;
  overflow-y: auto;
}

.member-detail-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.md-avatar {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  font-size: 14px;
  font-weight: 700;
  color: #5b4cf0;
  background: linear-gradient(135deg, rgb(91 76 240 / 18%), rgb(91 76 240 / 8%));
  border-radius: 10px;
}

.md-identity {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 2px;
  min-width: 0;

  strong {
    font-size: 13.5px;
    color: var(--app-text-1);
  }

  small {
    overflow: hidden;
    font-size: 11.5px;
    color: var(--app-text-3);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.member-detail-head .member-status {
  flex: 0 0 auto;
}

.member-detail-cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.md-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  padding: 8px 10px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 8px;
}

.md-key {
  font-size: 10.5px;
  color: var(--app-text-3);
}

.md-val {
  overflow: hidden;
  font-size: 12px;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.member-detail-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 4px;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--app-text-2);
  border-top: 1px dashed var(--app-border);
}

.md-count {
  font-size: 10.5px;
  font-weight: 400;
  color: var(--app-text-3);
}

/* ===== 模型故障切换轨迹 ===== */
.member-failover {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.failover-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0;
  margin: 0;
  list-style: none;

  li {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: baseline;
    padding: 6px 10px;
    font-size: 11.5px;
    background: var(--app-surface-soft);
    border-left: 3px solid rgb(245 158 11 / 55%);
    border-radius: 6px;
  }

  li.success {
    border-left-color: rgb(34 197 94 / 60%);
  }
}

.fo-model {
  font-weight: 600;
  color: var(--app-text-1);
}

.fo-kind {
  color: #b45309;
}

li.success .fo-kind {
  color: #15803d;
}

.fo-reason {
  overflow: hidden;
  color: var(--app-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.md-open-btn {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  align-self: flex-start;
  padding: 7px 14px;
  font-size: 12px;
  font-weight: 600;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(135deg, #5b4cf0, #7c5cff);
  border: none;
  border-radius: 8px;
  box-shadow: 0 6px 16px rgb(91 76 240 / 28%);
  transition: all 0.16s ease;

  &:hover {
    filter: brightness(1.06);
    transform: translateY(-1px);
  }
}

.member-detail-output {
  min-height: 220px;
  max-height: clamp(320px, 56vh, 620px);
  margin: 0;
  padding: 12px 14px;
  overflow: auto;
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--app-text-2);
  white-space: pre-wrap;
  word-break: break-word;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 8px;
}

.avatar {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  font-size: 12px;
  font-weight: 700;
  color: #5b4cf0;
  background: rgb(91 76 240 / 12%);
  border-radius: 8px;
}

.member-info {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.member-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;

  strong {
    font-size: 11.5px;
    color: var(--app-text-1);
  }
}

.member-status {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 10px;
  color: var(--app-text-3);

  .status-dot {
    width: 5px;
    height: 5px;
    background: #94a3b8;
    border-radius: 50%;

    &.working {
      background: #5b4cf0;
      animation: pulse 1.4s ease-in-out infinite;
    }

    &.completed {
      background: #16a34a;
    }

    &.error {
      background: #ef4444;
    }
  }
}

.member-role {
  overflow: hidden;
  font-size: 10.5px;
  color: var(--app-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.member-live {
  margin-top: 3px;
  overflow: hidden;
  font-size: 10px;
  line-height: 1.4;
  color: #5b4cf0;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* ===== 任务依赖图 ===== */
.dag-wrap {
  overflow-x: auto;
}

.dag-canvas {
  position: relative;
  display: inline-flex;
  align-items: stretch;
  min-width: 100%;
  padding: 2px 1px;

  &.stacked {
    flex-direction: column;
  }
}

/* 连线画在卡片下层，随容器一起滚动 */
.dag-edges {
  position: absolute;
  inset: 0;
  z-index: 0;
  overflow: visible;
  pointer-events: none;
}

.dag-edge {
  fill: none;
  stroke: var(--app-border-strong, #cbd5e1);
  stroke-width: 1.5;
  stroke-linecap: round;
  opacity: 0.9;
  transition: stroke 0.16s ease, opacity 0.16s ease, stroke-width 0.16s ease;

  &.active {
    stroke: #5b4cf0;
    stroke-width: 2;
    opacity: 1;
  }

  &.muted {
    opacity: 0.1;
  }
}

.arrow-head {
  fill: var(--app-border-strong, #cbd5e1);
}

.arrow-head-active {
  fill: #5b4cf0;
}

.dag-level {
  position: relative;
  z-index: 1;
  display: flex;
  flex: 0 0 auto;
  flex-direction: column;
  gap: 8px;
  min-width: 214px;
  max-width: 300px;
}

/* 层级之间的留白：横向靠 SVG 连线表达依赖，纵向堆叠时用箭头提示流向 */
.dag-gap {
  display: flex;
  flex: 0 0 56px;
  align-items: center;
  justify-content: center;
  color: var(--app-text-3);
}

.gap-arrow {
  font-size: 13px;
}

.dag-canvas.stacked {
  .dag-level {
    min-width: 0;
    max-width: none;
  }

  .dag-gap {
    flex: 0 0 30px;
    width: 100%;
  }
}

.task-card {
  position: relative;
  padding: 9px 10px 9px 13px;
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 10px;
  box-shadow: 0 1px 2px rgb(16 24 40 / 4%);
  transition: border-color 0.16s ease, box-shadow 0.16s ease, transform 0.16s ease,
    opacity 0.16s ease;

  /* 左侧状态色条：一眼区分执行中 / 完成 / 失败 */
  &::before {
    position: absolute;
    top: 9px;
    bottom: 9px;
    left: -1px;
    width: 3px;
    content: '';
    background: #cbd5e1;
    border-radius: 3px;
  }

  &.in_progress {
    border-color: rgb(91 76 240 / 32%);
    box-shadow: 0 0 0 3px rgb(91 76 240 / 7%);

    &::before {
      background: linear-gradient(180deg, #8b7cff, #5b4cf0);
    }
  }

  &.completed::before {
    background: #16a34a;
  }

  &.failed::before {
    background: #ef4444;
  }

  &.skipped {
    opacity: 0.82;

    &::before {
      background: #f59e0b;
    }
  }

  /* 验证 / 审查任务：顶部描边区分，便于快速识别门禁环节 */
  &.stage-verification {
    border-top: 2px solid rgb(13 148 136 / 55%);
  }

  &.stage-review {
    border-top: 2px solid rgb(245 158 11 / 55%);
  }

  /* 汇总节点：队长合成，用主色描边突出收尾环节 */
  &.stage-summary {
    border-top: 2px solid rgb(91 76 240 / 55%);
  }

  &:hover {
    border-color: var(--app-border-strong, #cbd5e1);
    box-shadow: 0 6px 16px rgb(16 24 40 / 9%);
    transform: translateY(-1px);
  }

  /* 悬停任务时，与它无关的卡片淡出，突出上下游链路 */
  &.dimmed {
    opacity: 0.3;
  }
}

.task-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.task-head-left {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.task-id {
  padding: 0 5px;
  font-size: 10px;
  font-weight: 700;
  line-height: 16px;
  color: #5b4cf0;
  background: rgb(91 76 240 / 9%);
  border-radius: 5px;
}

.stage-tag {
  padding: 0 6px;
  font-size: 9.5px;
  line-height: 15px;
  color: #475569;
  white-space: nowrap;
  background: rgb(100 116 139 / 12%);
  border-radius: 999px;

  &.analysis {
    color: #0369a1;
    background: rgb(2 132 199 / 12%);
  }

  &.implementation {
    color: #5b4cf0;
    background: rgb(91 76 240 / 10%);
  }

  &.verification {
    color: #0f766e;
    background: rgb(13 148 136 / 14%);
  }

  &.review {
    color: #b45309;
    background: rgb(245 158 11 / 14%);
  }

  &.integration {
    color: #7c3aed;
    background: rgb(124 58 237 / 12%);
  }

  &.work {
    color: #475569;
    background: rgb(100 116 139 / 12%);
  }

  &.summary {
    color: #5b4cf0;
    background: rgb(91 76 240 / 12%);
  }
}

.task-status {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 3px;
  padding: 0 6px;
  font-size: 10px;
  line-height: 17px;
  color: var(--app-text-3);
  white-space: nowrap;
  background: rgb(100 116 139 / 9%);
  border-radius: 999px;

  &.in_progress {
    color: #4f46e5;
    background: rgb(91 76 240 / 10%);
  }

  &.completed {
    color: #15803d;
    background: rgb(22 163 74 / 10%);
  }

  &.failed {
    color: #b42318;
    background: rgb(239 68 68 / 10%);
  }

  &.skipped {
    color: #b45309;
    background: rgb(245 158 11 / 12%);
  }
}

.task-subject {
  display: -webkit-box;
  margin-top: 5px;
  overflow: hidden;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--app-text-1);
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.task-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  align-items: center;
  margin-top: 6px;
  font-size: 10px;
  color: var(--app-text-3);
}

.assignee {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.deps {
  padding: 0 5px;
  line-height: 15px;
  color: #4f46e5;
  white-space: nowrap;
  background: rgb(91 76 240 / 8%);
  border-radius: 999px;
}

.task-time {
  margin-left: auto;
}

.task-result {
  margin-top: 7px;
  padding-top: 7px;
  border-top: 1px dashed var(--app-border);

  pre {
    max-height: 180px;
    margin: 0;
    overflow: auto;
    font-family: inherit;
    font-size: 10.5px;
    line-height: 1.55;
    color: var(--app-text-2);
    white-space: pre-wrap;
    word-break: break-word;
  }
}

.task-error {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.5;
  color: #b42318;
}

.task-empty {
  margin: 0;
  font-size: 10.5px;
  color: var(--app-text-3);
}

/* ===== 完成总结 ===== */
.summary-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  margin-top: 12px;
  border-radius: var(--app-radius-sm);

  &.completed {
    color: #15803d;
    background: rgb(34 197 94 / 9%);
    border: 1px solid rgb(34 197 94 / 24%);
  }

  &.failed {
    color: #b42318;
    background: rgb(239 68 68 / 8%);
    border: 1px solid rgb(239 68 68 / 22%);
  }
}

.summary-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;

  strong {
    font-size: 12.5px;
  }
}

.summary-stats {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 10.5px;
}

.stat {
  padding: 1px 8px;
  border-radius: 999px;

  &.ok {
    background: rgb(22 163 74 / 15%);
  }

  &.err {
    background: rgb(239 68 68 / 15%);
  }

  &.warn {
    background: rgb(245 158 11 / 15%);
  }

  &.total {
    background: rgb(100 116 139 / 12%);
  }
}

/* ===== 看板入口 ===== */
.board-entry {
  display: flex;
  justify-content: flex-end;
  padding-top: 10px;
  margin-top: 10px;
  border-top: 1px dashed var(--app-border);
}

.board-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 600;
  color: #5b4cf0;
  cursor: pointer;
  background: rgb(91 76 240 / 8%);
  border: 1px solid rgb(91 76 240 / 20%);
  border-radius: 999px;
  transition: background 0.16s ease, color 0.16s ease;

  .el-icon {
    font-size: 12px;
  }

  &:hover {
    color: #fff;
    background: #5b4cf0;
    border-color: #5b4cf0;
  }
}

.board-btn-arrow {
  transition: transform 0.16s ease;
}

.board-btn:hover .board-btn-arrow {
  transform: translateX(2px);
}

.spin {
  animation: spin 1s linear infinite;
}

.panel-expand-enter-active,
.panel-expand-leave-active {
  transition: opacity 0.18s ease;
}

.panel-expand-enter-from,
.panel-expand-leave-to {
  opacity: 0;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 1;
  }

  50% {
    opacity: 0.35;
  }
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 720px) {
  .timeline {
    flex-wrap: wrap;
  }

  .tl-connector {
    display: none;
  }

  .member-strip {
    grid-template-columns: 1fr;
  }
}
</style>
