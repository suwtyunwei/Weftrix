<template>
  <div class="teams-page">
    <!-- 顶部概览 -->
    <div class="board-header">
      <div class="header-main">
        <div class="title-row">
          <h2>多 Agent 协作</h2>
          <el-tag size="small" effect="plain" :type="config.enabled ? 'success' : 'info'">
            {{ config.enabled ? '协作已开启' : '协作已关闭' }}
          </el-tag>
        </div>
        <p class="sub">
          队长拆解目标 · 成员按依赖并行执行 · 触发方式
          {{ config.trigger === 'always' ? '自动' : '/team 命令' }} · 最多
          {{ config.max_members }} 名成员
        </p>
      </div>

      <div class="header-actions">
        <el-tooltip
          content="开启后每 3 秒自动刷新看板的协作列表与执行状态；关闭后仅点击「刷新」时更新"
          placement="top"
        >
          <el-switch
            v-model="autoRefresh"
            size="small"
            inline-prompt
            active-text="自动刷新"
            inactive-text="手动刷新"
          />
        </el-tooltip>
        <el-button size="small" :icon="Refresh" :loading="refreshing" @click="refresh()">
          刷新
        </el-button>
        <el-button size="small" :icon="ChatDotRound" @click="goChat">发起协作</el-button>
      </div>
    </div>

    <el-alert
      v-if="!config.enabled"
      class="board-alert"
      type="warning"
      :closable="false"
      show-icon
      title="多 Agent 协作当前关闭"
      description="在 设置 → 能力集成 → 多 Agent 协作 中开启后，发送 /team <目标> 即可发起协作。"
    />

    <div class="board-body">
      <!-- 团队列表 -->
      <aside v-loading="loading" class="team-list">
        <div class="list-head">
          <span>团队运行</span>
          <span class="list-count">
            {{ filteredTeams.length }}
            <template v-if="filteredTeams.length !== teams.length">/ {{ teams.length }}</template>
          </span>
        </div>

        <div class="list-filters">
          <el-input
            v-model="keyword"
            size="small"
            placeholder="搜索团队名称或目标"
            clearable
            :prefix-icon="Search"
          />
          <el-select v-model="statusFilter" size="small">
            <el-option label="全部状态" value="all" />
            <el-option label="运行中" value="running" />
            <el-option label="已完成" value="completed" />
            <el-option label="失败" value="failed" />
          </el-select>
        </div>

        <div
          v-for="item in filteredTeams"
          :key="item.team_id"
          class="team-item"
          :class="{ active: item.team_id === selectedId }"
          @click="selectTeam(item.team_id)"
        >
          <div class="item-top">
            <span class="status-dot" :class="item.status" />
            <span class="item-name" :title="item.team_name">{{ item.team_name }}</span>
            <span class="item-progress">{{ item.task_completed }}/{{ item.task_total }}</span>
          </div>
          <p class="item-goal" :title="item.goal">{{ item.goal }}</p>
          <div class="progress-track">
            <div
              class="progress-fill"
              :class="item.status"
              :style="{ width: `${percentOf(item)}%` }"
            />
          </div>
          <div class="item-meta">
            <span>{{ relativeTime(item.updated_at) }}</span>
            <span v-if="item.member_count">{{ item.member_count }} 名成员</span>
            <span v-if="item.task_failed" class="failed">{{ item.task_failed }} 失败</span>
          </div>
        </div>

        <div v-if="!filteredTeams.length && !loading" class="list-empty">
          <template v-if="teams.length">
            没有匹配的团队<br />
            <el-button link size="small" type="primary" @click="resetFilters">清空筛选</el-button>
          </template>
          <template v-else>
            暂无团队运行记录<br />在对话中发送 /team 目标 即可发起协作
          </template>
        </div>
      </aside>

      <!-- 团队详情：成员分栏 + 任务卡 -->
      <section v-loading="loadingDetail" class="team-detail">
        <template v-if="team">
          <header class="detail-head">
            <div class="head-left">
              <h3>{{ team.team_name || '协作团队' }}</h3>
              <el-tag size="small" :type="statusType(team.status)">
                {{ statusText(team.status) }}
              </el-tag>
              <span v-if="team.plan_source" class="plan-badge" :class="team.plan_source">
                {{
                  team.plan_source === 'model'
                    ? '模型规划'
                    : team.plan_source === 'fast'
                      ? '快速规划'
                      : '模板规划'
                }}
              </span>
            </div>
            <div class="head-actions">
              <el-radio-group v-model="viewMode" size="small">
                <el-radio-button value="lanes">泳道</el-radio-button>
                <el-radio-button value="graph">依赖图</el-radio-button>
              </el-radio-group>
              <el-button link size="small" @click="openSession">查看会话</el-button>
            </div>
          </header>

          <p class="goal-row">
            <el-icon><Aim /></el-icon>
            <span>{{ team.goal }}</span>
            <span v-if="team.plan_warning" class="plan-warning" :title="team.plan_warning">
              {{ team.plan_warning }}
            </span>
          </p>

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
                <el-icon v-else-if="stepStatus(step.key) === 'active'" class="spin">
                  <Loading />
                </el-icon>
                <span v-else>{{ idx + 1 }}</span>
              </div>
              <div class="tl-label">{{ step.label }}</div>
              <div v-if="idx < TIMELINE_STEPS.length - 1" class="tl-connector" />
            </div>
          </div>

          <!-- 统计 -->
          <div class="stat-row">
            <span class="stat">成员 {{ team.members.length }}</span>
            <span class="stat">任务 {{ team.tasks.length }}</span>
            <span class="stat ok">完成 {{ statCounts.completed }}</span>
            <span v-if="statCounts.failed" class="stat err">失败 {{ statCounts.failed }}</span>
            <span v-if="statCounts.skipped" class="stat warn">跳过 {{ statCounts.skipped }}</span>
            <el-tooltip
              v-if="team.verdict === 'fail'"
              placement="bottom"
              :show-after="120"
            >
              <template #content>
                <div class="gate-tip">
                  <div class="gate-tip-title">未通过门禁的任务</div>
                  <div v-for="item in gateFailureTasks" :key="item.id" class="gate-tip-item">
                    {{ item.id }} · {{ item.subject }}
                  </div>
                  <div v-if="!gateFailureTasks.length" class="gate-tip-item">未记录具体失败任务</div>
                </div>
              </template>
              <span class="stat gate fail">门禁未通过</span>
            </el-tooltip>
            <span v-else-if="team.verdict === 'pass'" class="stat gate pass">门禁通过</span>
            <span
              v-if="focusedMember"
              class="stat focus"
              title="点击取消成员聚焦"
              @click="focusedMember = ''"
            >
              聚焦 {{ focusedMember }} ×
            </span>
            <span class="stat total">{{ formatDuration(team.duration_ms) || elapsedText }}</span>
          </div>

          <!-- 成员泳道 -->
          <div v-if="viewMode === 'lanes'" ref="lanesRef" class="lanes">
            <section
              v-for="lane in lanes"
              :key="lane.member.name"
              class="lane"
              :class="{ focused: focusedMember === lane.member.name }"
              :data-member="lane.member.name"
            >
              <header
                class="lane-head"
                :class="lane.member.status"
                title="点击聚焦该成员，再次点击取消"
                @click="toggleMemberFocus(lane.member.name)"
              >
                <span class="avatar">{{ lane.member.name.slice(0, 1) }}</span>
                <div class="lane-title">
                  <strong>{{ lane.member.name }}</strong>
                  <small>{{ lane.member.role || '团队成员' }}</small>
                  <small v-if="lane.member.model || lane.member.task_id" class="lane-extra">
                    <span
                      v-if="lane.member.model"
                      class="lane-model"
                      :title="lane.member.model_reason || lane.member.model"
                    >
                      {{ modelModeText(lane.member.model_mode) }} · {{ lane.member.model }}
                    </span>
                    <span v-if="lane.member.task_id" class="lane-task">
                      当前 {{ lane.member.task_id }}
                    </span>
                    <span
                      v-if="lane.member.failover && lane.member.failover.length"
                      class="lane-failover"
                      :title="failoverTooltip(lane.member)"
                    >
                      切换 {{ lane.member.failover.filter((item) => item.outcome === 'success').length }}
                    </span>
                  </small>
                </div>
                <span class="lane-status">
                  <i class="status-dot" :class="lane.member.status" />
                  {{ memberStatusText(lane.member.status) }}
                </span>
                <button
                  v-if="team?.team_id && lane.member.name !== '未分配'"
                  type="button"
                  class="lane-session"
                  title="查看成员会话"
                  @click.stop="openMemberSession(lane.member.name)"
                >
                  <el-icon><ChatDotRound /></el-icon>
                </button>
              </header>

              <div class="lane-body">
                <div
                  v-for="task in lane.tasks"
                  :key="task.id"
                  class="task-card"
                  :class="task.status"
                  @click="openTask(task)"
                >
                  <div class="task-top">
                    <span class="task-id">{{ task.id }}</span>
                    <span class="task-status" :class="task.status">
                      {{ taskStatusText(task.status) }}
                    </span>
                  </div>
                  <div class="task-subject">{{ task.subject }}</div>
                  <div class="task-meta">
                    <span v-if="task.dependencies.length" class="deps">
                      依赖 {{ task.dependencies.join('、') }}
                    </span>
                    <span v-if="task.duration_ms" class="dur">
                      {{ formatDuration(task.duration_ms) }}
                    </span>
                  </div>
                  <p v-if="task.error" class="task-error">{{ task.error }}</p>
                </div>

                <div v-if="!lane.tasks.length" class="lane-empty">暂无任务</div>
              </div>
            </section>
          </div>

          <!-- 依赖图 -->
          <TeamDependencyGraph
            v-else
            class="detail-graph"
            :tasks="team.tasks"
            :focused-member="focusedMember"
            @select-task="openTask"
            @focus-member="focusMember"
          />
        </template>

        <div v-else-if="!loadingDetail" class="detail-empty">
          <el-empty description="选择左侧团队查看成员分工与任务进度" />
        </div>
      </section>
    </div>

    <!-- 任务详情 -->
    <el-drawer v-model="taskDrawerVisible" title="任务详情" size="420px">
      <div v-if="activeTask" class="drawer-body">
        <div v-if="team?.verdict === 'fail'" class="gate-banner fail">
          <div class="gate-banner-title">门禁未通过</div>
          <p class="gate-banner-desc">团队质量门禁结论为未通过，以下任务未达标。</p>
          <div class="gate-task-list">
            <button
              v-for="item in gateFailureTasks"
              :key="item.id"
              class="gate-task"
              :class="{ current: item.id === activeTask.id }"
              @click="switchTask(item.id)"
            >
              {{ item.id }} · {{ item.subject }}
            </button>
            <span v-if="!gateFailureTasks.length" class="gate-empty">未记录具体失败任务</span>
          </div>
        </div>
        <div v-else-if="team?.verdict === 'pass'" class="gate-banner pass">质量门禁通过</div>

        <div class="drawer-head">
          <span class="task-id">{{ activeTask.id }}</span>
          <el-tag size="small" :type="taskTagType(activeTask.status)">
            {{ taskStatusText(activeTask.status) }}
          </el-tag>
        </div>
        <p class="drawer-subject">{{ activeTask.subject }}</p>

        <dl class="detail-list">
          <div class="detail-row">
            <dt>负责人</dt>
            <dd>{{ activeTask.assignee }}</dd>
          </div>
          <div class="detail-row">
            <dt>阶段</dt>
            <dd>{{ stageText(activeTask.stage) }}</dd>
          </div>
          <div class="detail-row">
            <dt>状态</dt>
            <dd>{{ taskStatusText(activeTask.status) }}</dd>
          </div>
          <div class="detail-row">
            <dt>耗时</dt>
            <dd>{{ formatDuration(activeTask.duration_ms) || '-' }}</dd>
          </div>
          <div class="detail-row">
            <dt>依赖</dt>
            <dd class="dep-list">
              <template v-if="activeTask.dependencies.length">
                <button
                  v-for="dep in activeTask.dependencies"
                  :key="dep"
                  class="dep-chip"
                  :class="{ missing: !hasTask(dep) }"
                  :disabled="!hasTask(dep)"
                  @click="switchTask(dep)"
                >
                  {{ dep }}
                </button>
              </template>
              <span v-else class="muted">无</span>
            </dd>
          </div>
        </dl>

        <div class="drawer-section">
          <h4>任务产出</h4>
          <pre v-if="activeTask.result_preview" class="task-output">{{ activeTask.result_preview }}</pre>
          <p v-else class="task-output empty">暂无产出</p>
        </div>

        <div v-if="activeTask.error" class="drawer-section">
          <h4>错误信息</h4>
          <pre class="task-output error">{{ activeTask.error }}</pre>
        </div>
      </div>
      <div v-else class="drawer-body">
        <p class="muted">任务已不存在</p>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Aim, ChatDotRound, Check, Loading, Refresh, Search } from '@element-plus/icons-vue'
import { getAgentTeam, getAgentTeamConfig, listAgentTeams } from '@/api/agentTeams'
import type {
  AgentTeamMember,
  AgentTeamState,
  AgentTeamSummary,
  AgentTeamTask,
  AgentTeamTaskStatus
} from '@/types'
import TeamDependencyGraph from './TeamDependencyGraph.vue'

const TIMELINE_STEPS = [
  { key: 'planning', label: '规划' },
  { key: 'executing', label: '执行' },
  { key: 'synthesizing', label: '汇总' },
  { key: 'completed', label: '完成' }
] as const

const STAGE_TEXT: Record<string, string> = {
  analysis: '需求分析',
  implementation: '实现',
  verification: '验证',
  review: '审查',
  integration: '集成',
  work: '执行'
}

const route = useRoute()
const router = useRouter()

const teams = ref<AgentTeamSummary[]>([])
const selectedId = ref('')
const team = ref<AgentTeamState | null>(null)
const config = reactive({
  enabled: false,
  trigger: 'command',
  max_members: 4
})
const loading = ref(true)
const loadingDetail = ref(false)
const refreshing = ref(false)
const autoRefresh = ref(true)
const now = ref(new Date())

const viewMode = ref<'lanes' | 'graph'>('lanes')
const keyword = ref('')
const statusFilter = ref<'all' | AgentTeamSummary['status']>('all')
const focusedMember = ref('')
const lanesRef = ref<HTMLElement | null>(null)

const taskDrawerVisible = ref(false)
const activeTaskId = ref('')

const filteredTeams = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return teams.value.filter((item) => {
    if (statusFilter.value !== 'all' && item.status !== statusFilter.value) return false
    if (!kw) return true
    return `${item.team_name} ${item.goal}`.toLowerCase().includes(kw)
  })
})

const activeTask = computed<AgentTeamTask | null>(
  () => team.value?.tasks.find((item) => item.id === activeTaskId.value) || null
)

const gateFailureTasks = computed<AgentTeamTask[]>(() => {
  const state = team.value
  if (!state?.gate_failures?.length) return []
  const tasks = state.tasks || []
  return state.gate_failures
    .map((id) => tasks.find((item) => item.id === id))
    .filter((item): item is AgentTeamTask => Boolean(item))
})

let pollTimer: ReturnType<typeof setInterval> | null = null
let clockTimer: ReturnType<typeof setInterval> | null = null
let listInFlight = false
let detailInFlight = false

interface Lane {
  member: AgentTeamMember
  tasks: AgentTeamTask[]
}

const lanes = computed<Lane[]>(() => {
  const state = team.value
  if (!state) return []
  const tasks = state.tasks || []
  const members = state.members || []
  const groups = new Map<string, AgentTeamTask[]>()
  for (const task of tasks) {
    const list = groups.get(task.assignee) || []
    list.push(task)
    groups.set(task.assignee, list)
  }
  const result: Lane[] = members.map((member) => ({
    member,
    tasks: groups.get(member.name) || []
  }))
  const known = new Set(members.map((member) => member.name))
  const orphan = tasks.filter((task) => !known.has(task.assignee))
  if (orphan.length) {
    result.push({
      member: {
        name: '未分配',
        role: '未匹配到成员',
        description: '',
        status: 'idle',
        task_id: null,
        output: '',
        model: ''
      },
      tasks: orphan
    })
  }
  return result
})

const statCounts = computed(() => {
  const tasks = team.value?.tasks || []
  return {
    completed: tasks.filter((item) => item.status === 'completed').length,
    failed: tasks.filter((item) => item.status === 'failed').length,
    skipped: tasks.filter((item) => item.status === 'skipped').length
  }
})

const elapsedText = computed(() => {
  if (!team.value?.started_at) return ''
  const start = team.value.started_at
  const end = team.value.ended_at || now.value.getTime()
  return formatDuration(Math.max(0, end - start))
})

onMounted(async () => {
  await Promise.all([loadConfig(), loadTeams(true)])
  pollTimer = setInterval(() => {
    if (autoRefresh.value) {
      loadTeams(false, true)
      loadDetail(true)
    }
  }, 3000)
  clockTimer = setInterval(() => {
    now.value = new Date()
  }, 1000)
})

onBeforeUnmount(() => {
  if (pollTimer) clearInterval(pollTimer)
  if (clockTimer) clearInterval(clockTimer)
})

async function loadConfig() {
  try {
    const res = await getAgentTeamConfig()
    Object.assign(config, {
      enabled: res.data.enabled,
      trigger: res.data.trigger,
      max_members: res.data.max_members
    })
  } catch {
    /* 配置读取失败不影响看板主体 */
  }
}

async function loadTeams(initial = false, silent = false) {
  if (listInFlight) return
  listInFlight = true
  if (initial) loading.value = true
  else if (!silent) refreshing.value = true
  try {
    const res = await listAgentTeams({ limit: 50 })
    teams.value = res.data.teams
    if (!selectedId.value || !teams.value.some((item) => item.team_id === selectedId.value)) {
      // 深链：优先使用 query.team，不存在时回退到第一个团队
      const queryTeam = typeof route.query.team === 'string' ? route.query.team : ''
      const target =
        teams.value.find((item) => item.team_id === queryTeam) || teams.value[0]
      if (target) await selectTeam(target.team_id)
      else {
        selectedId.value = ''
        team.value = null
      }
    }
  } finally {
    listInFlight = false
    loading.value = false
    refreshing.value = false
  }
}

async function selectTeam(teamId: string) {
  selectedId.value = teamId
  focusedMember.value = ''
  taskDrawerVisible.value = false
  syncQuery(teamId)
  await loadDetail()
}

/** 深链：选中团队同步到 ?team=，刷新/分享可直达 */
function syncQuery(teamId: string) {
  if (route.query.team === teamId) return
  void router.replace({ query: { ...route.query, team: teamId } })
}

watch(
  () => route.query.team,
  (value) => {
    const id = typeof value === 'string' ? value : ''
    if (!id || id === selectedId.value) return
    if (!teams.value.some((item) => item.team_id === id)) return
    selectedId.value = id
    focusedMember.value = ''
    taskDrawerVisible.value = false
    void loadDetail()
  }
)

watch(viewMode, (mode) => {
  if (mode === 'lanes' && focusedMember.value) scrollToMember(focusedMember.value)
})

async function loadDetail(silent = false) {
  if (!selectedId.value || detailInFlight) return
  const target = selectedId.value
  detailInFlight = true
  if (!silent) loadingDetail.value = true
  try {
    const res = await getAgentTeam(target)
    // 轮询期间用户已切换团队时丢弃旧响应
    if (selectedId.value === target) team.value = res.data.team
  } finally {
    detailInFlight = false
    loadingDetail.value = false
  }
}

async function refresh() {
  refreshing.value = true
  try {
    await Promise.all([loadTeams(true), loadConfig()])
  } finally {
    refreshing.value = false
  }
}

function goChat() {
  router.push('/chat')
}

function openSession() {
  if (!team.value?.session_id) return
  router.push({ path: '/chat', query: { session: team.value.session_id } })
}

function openTask(task: AgentTeamTask) {
  activeTaskId.value = task.id
  taskDrawerVisible.value = true
}

function switchTask(taskId: string) {
  if (!hasTask(taskId)) return
  activeTaskId.value = taskId
  taskDrawerVisible.value = true
}

function hasTask(taskId: string): boolean {
  return Boolean(team.value?.tasks.some((item) => item.id === taskId))
}

function stageText(stage?: string): string {
  if (!stage) return '未标注'
  return STAGE_TEXT[stage] || stage
}

function resetFilters() {
  keyword.value = ''
  statusFilter.value = 'all'
}

function toggleMemberFocus(name: string) {
  if (focusedMember.value === name) {
    focusedMember.value = ''
    return
  }
  focusMember(name)
}

/** 打开成员会话回放页 */
function openMemberSession(name: string) {
  const teamId = team.value?.team_id
  if (!teamId || !name) return
  router.push({
    name: 'AgentTeamMemberSession',
    params: { teamId, memberName: name }
  })
}

function focusMember(name: string) {
  focusedMember.value = name
  if (viewMode.value === 'lanes') scrollToMember(name)
}

function scrollToMember(name: string) {
  nextTick(() => {
    const container = lanesRef.value
    if (!container) return
    const target = Array.from(container.querySelectorAll<HTMLElement>('.lane')).find(
      (el) => el.dataset.member === name
    )
    target?.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' })
  })
}

function percentOf(item: AgentTeamSummary): number {
  if (!item.task_total) return 0
  return Math.round((item.task_completed / item.task_total) * 100)
}

function statusText(status: AgentTeamSummary['status']): string {
  return { running: '运行中', completed: '已完成', failed: '失败' }[status] || status
}

function statusType(status: AgentTeamSummary['status']): 'primary' | 'success' | 'danger' {
  if (status === 'running') return 'primary'
  if (status === 'completed') return 'success'
  return 'danger'
}

function stepStatus(key: string): 'done' | 'active' | 'pending' {
  const phase = team.value?.phase || ''
  const order = ['planning', 'executing', 'synthesizing', 'completed']
  // 已完成：所有阶段（含“完成”节点）都是 done，避免最后一个节点一直转圈
  if (phase === 'completed' || team.value?.status === 'completed') return 'done'
  if (phase === 'failed') {
    return order.indexOf(key) < order.indexOf('executing') ? 'done' : 'pending'
  }
  const current = order.indexOf(phase)
  const step = order.indexOf(key)
  if (step < current) return 'done'
  if (step === current) return 'active'
  return 'pending'
}

function memberStatusText(status: AgentTeamMember['status']): string {
  return { idle: '待命', working: '执行中', completed: '已完成', error: '失败' }[status] || status
}

/** 成员模型来源：继承团队模型 / 独立指定 / 智能路由 */
function modelModeText(mode?: string): string {
  if (mode === 'explicit') return '独立'
  if (mode === 'route') return '路由'
  return '继承'
}

/** 把成员故障切换记录压成一句悬浮提示 */
function failoverTooltip(member: AgentTeamMember): string {
  const entries = member.failover || []
  if (!entries.length) return ''
  return entries
    .map((item) => {
      const state = item.outcome === 'success' ? '成功' : item.kind || '失败'
      return `${item.label || item.model}: ${state}${item.reason ? `（${item.reason}）` : ''}`
    })
    .join('\n')
}

function taskStatusText(status: AgentTeamTaskStatus): string {
  return (
    {
      pending: '等待依赖',
      in_progress: '执行中',
      completed: '完成',
      failed: '失败',
      skipped: '已跳过'
    }[status] || status
  )
}

function taskTagType(status: AgentTeamTaskStatus): 'info' | 'primary' | 'success' | 'danger' | 'warning' {
  if (status === 'in_progress') return 'primary'
  if (status === 'completed') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'skipped') return 'warning'
  return 'info'
}

/** 后端时间可能无时区（UTC），补 Z 后再按本地时间展示 */
function parseTime(value?: string | null): Date | null {
  if (!value) return null
  const hasZone = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value)
  const date = new Date(hasZone ? value : `${value}Z`)
  return Number.isNaN(date.getTime()) ? null : date
}

function relativeTime(value?: string | null): string {
  const date = parseTime(value)
  if (!date) return '-'
  const diff = now.value.getTime() - date.getTime()
  if (diff < 60_000) return '刚刚'
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`
  return `${Math.floor(diff / 86_400_000)} 天前`
}

function formatDuration(ms: number | null | undefined): string {
  if (!ms || ms < 0) return ''
  if (ms < 1000) return `${ms}ms`
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`
  const minutes = Math.floor(ms / 60_000)
  const seconds = Math.round((ms % 60_000) / 1000)
  return `${minutes}m ${seconds}s`
}
</script>

<style scoped lang="scss">
.teams-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  padding: 16px;
  overflow: hidden;

  :deep(.el-alert) {
    border-radius: var(--app-radius);
  }
}

.board-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 20px;
  padding: 14px 18px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  box-shadow: var(--app-shadow-sm);
}

.header-main {
  flex: 1;
  min-width: 240px;

  .title-row {
    display: flex;
    align-items: center;
    gap: 10px;

    h2 {
      margin: 0;
      font-size: 18px;
      font-weight: 600;
      color: var(--app-text-1);
    }
  }

  .sub {
    margin: 4px 0 0;
    font-size: 12px;
    color: var(--app-text-3);
  }
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.board-alert {
  margin: 0;
}

.board-body {
  display: flex;
  flex: 1;
  gap: 12px;
  min-height: 0;
}

/* ===== 团队列表 ===== */
.team-list {
  display: flex;
  flex: 0 0 292px;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  overflow-y: auto;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  box-shadow: var(--app-shadow-sm);
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 2px 4px 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-2);

  .list-count {
    padding: 0 7px;
    font-size: 11px;
    line-height: 18px;
    color: var(--app-text-2);
    background: var(--app-bg);
    border-radius: 9px;
  }
}

.list-filters {
  display: flex;
  flex-shrink: 0;
  flex-direction: column;
  gap: 6px;
  padding: 0 2px 2px;

  :deep(.el-select) {
    width: 100%;
  }
}

.team-item {
  flex-shrink: 0;
  padding: 9px 11px;
  cursor: pointer;
  background: var(--app-bg);
  border: 1px solid transparent;
  border-left: 3px solid var(--app-border);
  border-radius: 8px;
  transition: border-color 0.16s ease, background 0.16s ease;

  &:hover {
    border-color: var(--app-border-strong, #cbd5e1);
  }

  &.active {
    background: var(--app-primary-softer);
    border-color: var(--app-primary);
    border-left-color: var(--app-primary);
  }
}

.item-top {
  display: flex;
  align-items: center;
  gap: 6px;

  .status-dot {
    width: 7px;
    height: 7px;
    background: #94a3b8;
    border-radius: 50%;
    flex-shrink: 0;

    &.running {
      background: var(--app-primary);
      animation: pulse 1.4s ease-in-out infinite;
    }

    &.completed {
      background: #16a34a;
    }

    &.failed {
      background: #ef4444;
    }
  }

  .item-name {
    flex: 1;
    overflow: hidden;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .item-progress {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.item-goal {
  display: -webkit-box;
  margin: 5px 0 7px;
  overflow: hidden;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--app-text-2);
  word-break: break-word;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.progress-track {
  height: 4px;
  overflow: hidden;
  background: var(--app-surface-soft);
  border-radius: 999px;
}

.progress-fill {
  height: 100%;
  background: var(--app-primary);
  border-radius: inherit;
  transition: width 0.35s ease;

  &.completed {
    background: #16a34a;
  }

  &.failed {
    background: #ef4444;
  }
}

.item-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 6px;
  font-size: 10.5px;
  color: var(--app-text-3);

  .failed {
    color: #b42318;
  }
}

.list-empty {
  padding: 32px 12px;
  font-size: 12px;
  line-height: 1.8;
  text-align: center;
  color: var(--app-text-3);
  border: 1px dashed var(--app-border);
  border-radius: 8px;
}

/* ===== 团队详情 ===== */
.team-detail {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  padding: 14px 16px;
  overflow: hidden;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  box-shadow: var(--app-shadow-sm);
}

.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;

  .head-left {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }

  h3 {
    margin: 0;
    overflow: hidden;
    font-size: 15px;
    font-weight: 600;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.head-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
}

.plan-badge {
  padding: 1px 8px;
  font-size: 10px;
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

.goal-row {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 10px 0 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-2);

  .el-icon {
    flex-shrink: 0;
    margin-top: 3px;
    color: var(--app-primary);
  }
}

.plan-warning {
  flex-shrink: 0;
  max-width: 40%;
  padding: 1px 8px;
  overflow: hidden;
  font-size: 10.5px;
  color: #b45309;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: rgb(245 158 11 / 10%);
  border-radius: 999px;
}

.timeline {
  display: flex;
  padding: 4px 0 10px;
  overflow-x: auto;
  border-bottom: 1px dashed var(--app-border);
}

.tl-step {
  position: relative;
  display: flex;
  flex: 0 0 auto;
  flex-direction: column;
  align-items: center;
  width: 100px;

  &.done .tl-node {
    color: #fff;
    background: #16a34a;
    border-color: #16a34a;
  }

  &.active .tl-node {
    color: #fff;
    background: var(--app-primary);
    border-color: var(--app-primary);
    box-shadow: 0 0 0 3px var(--app-primary-softer);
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

  &.pending .tl-label {
    color: var(--app-text-3);
  }
}

.tl-node {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-size: 11px;
  font-weight: 700;
  border: 2px solid transparent;
  border-radius: 50%;
}

.tl-label {
  margin-top: 4px;
  font-size: 11px;
  font-weight: 600;
  color: var(--app-text-1);
}

.tl-connector {
  position: absolute;
  top: 12px;
  left: calc(100% - 2px);
  width: calc(100% - 4px);
  height: 2px;
  background: var(--app-border);
}

.stat-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 0;
}

.stat {
  padding: 2px 9px;
  font-size: 11px;
  color: var(--app-text-2);
  background: var(--app-bg);
  border-radius: 999px;

  &.ok {
    color: #15803d;
    background: rgb(22 163 74 / 12%);
  }

  &.err {
    color: #b42318;
    background: rgb(239 68 68 / 12%);
  }

  &.warn {
    color: #b45309;
    background: rgb(245 158 11 / 12%);
  }

  &.gate {
    font-weight: 600;

    &.pass {
      color: #15803d;
      background: rgb(22 163 74 / 12%);
    }

    &.fail {
      color: #b42318;
      cursor: help;
      background: rgb(239 68 68 / 12%);
    }
  }

  &.focus {
    color: var(--app-primary);
    cursor: pointer;
    background: var(--app-primary-softer);
  }

  &.total {
    margin-left: auto;
    background: transparent;
    color: var(--app-text-3);
  }
}

/* ===== 成员泳道 ===== */
.lanes {
  display: flex;
  flex: 1;
  gap: 10px;
  min-height: 0;
  padding-bottom: 4px;
  overflow-x: auto;
}

.lane {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  min-width: 250px;
  overflow: hidden;
  background: var(--app-bg);
  border: 1px solid var(--app-border);
  border-radius: 8px;
  transition: border-color 0.18s ease, box-shadow 0.18s ease;

  &.focused {
    border-color: var(--app-primary);
    box-shadow: 0 0 0 2px var(--app-primary-softer), 0 4px 14px rgb(16 24 40 / 6%);
  }
}

.lane-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 10px;
  cursor: pointer;
  user-select: none;
  background: var(--app-surface);
  border-bottom: 1px solid var(--app-border);
  transition: background 0.16s ease;

  &.working {
    background: var(--app-primary-softer);
  }

  &:hover {
    background: var(--app-surface-hover);
  }

  &.working:hover {
    background: var(--app-primary-softer);
  }
}

.avatar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--app-primary);
  background: var(--app-primary-soft);
  border-radius: 7px;
}

.lane-title {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;

  strong {
    font-size: 12px;
    color: var(--app-text-1);
  }

  small {
    overflow: hidden;
    font-size: 10.5px;
    color: var(--app-text-3);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .lane-extra {
    display: flex;
    flex-wrap: nowrap;
    gap: 5px;
    align-items: center;
    min-width: 0;
    margin-top: 1px;
  }

  .lane-model {
    flex: 0 1 auto;
    min-width: 0;
    padding: 0 5px;
    overflow: hidden;
    font-size: 10px;
    color: var(--app-primary);
    text-overflow: ellipsis;
    background: var(--app-primary-softer);
    border-radius: 999px;
  }

  .lane-task {
    flex-shrink: 0;
    font-size: 10px;
    color: var(--app-text-3);
  }

  .lane-failover {
    flex-shrink: 0;
    padding: 0 5px;
    font-size: 10px;
    color: #b45309;
    background: rgb(245 158 11 / 12%);
    border-radius: 999px;
  }
}

.lane-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  color: var(--app-text-3);

  .status-dot {
    width: 5px;
    height: 5px;
    background: #94a3b8;
    border-radius: 50%;

    &.working {
      background: var(--app-primary);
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

.lane-session {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  font-size: 12px;
  color: var(--app-text-3);
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 6px;
  transition: all 0.16s ease;

  &:hover {
    color: var(--app-primary);
    border-color: var(--app-primary);
  }
}

.lane-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 8px;
  padding: 9px;
  overflow-y: auto;
}

.task-card {
  padding: 8px 10px;
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-left: 3px solid #cbd5e1;
  border-radius: 7px;
  transition: box-shadow 0.16s ease, transform 0.16s ease;

  &.in_progress {
    border-left-color: var(--app-primary);
    box-shadow: 0 0 0 2px var(--app-primary-softer);
  }

  &.completed {
    border-left-color: #16a34a;
  }

  &.failed {
    border-left-color: #ef4444;
  }

  &.skipped {
    border-left-color: #f59e0b;
    opacity: 0.8;
  }

  &:hover {
    box-shadow: 0 4px 14px rgb(16 24 40 / 8%);
    transform: translateY(-1px);
  }
}

.task-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.task-id {
  font-size: 10.5px;
  font-weight: 700;
  color: var(--app-primary);
}

.task-status {
  font-size: 10px;
  color: var(--app-text-3);

  &.in_progress {
    color: var(--app-primary);
  }

  &.completed {
    color: #15803d;
  }

  &.failed {
    color: #b42318;
  }

  &.skipped {
    color: #b45309;
  }
}

.task-subject {
  display: -webkit-box;
  margin-top: 4px;
  overflow: hidden;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--app-text-1);
  word-break: break-word;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.task-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  margin-top: 5px;
  font-size: 10px;
  color: var(--app-text-3);

  .deps {
    color: var(--app-primary);
  }

  .dur {
    margin-left: auto;
  }
}

.task-error {
  display: -webkit-box;
  margin: 5px 0 0;
  overflow: hidden;
  font-size: 10.5px;
  line-height: 1.5;
  color: #b42318;
  word-break: break-word;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.lane-empty {
  padding: 22px 8px;
  font-size: 11px;
  text-align: center;
  color: var(--app-text-3);
  border: 1px dashed var(--app-border);
  border-radius: 7px;
}

.detail-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
}

.detail-graph {
  flex: 1;
  min-height: 0;
  margin-top: 2px;
}

.gate-tip {
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 12px;

  .gate-tip-title {
    margin-bottom: 2px;
    font-weight: 600;
  }
}

/* ===== 任务详情抽屉 ===== */
.drawer-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  font-size: 12px;
  color: var(--app-text-2);
}

.drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.drawer-subject {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.55;
  color: var(--app-text-1);
  word-break: break-word;
}

.detail-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 10px 12px;
  background: var(--app-bg);
  border-radius: 8px;
}

.detail-row {
  display: flex;
  gap: 10px;

  dt {
    flex: 0 0 44px;
    color: var(--app-text-3);
  }

  dd {
    flex: 1;
    margin: 0;
    color: var(--app-text-1);
    word-break: break-word;
  }
}

.dep-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.dep-chip {
  padding: 1px 8px;
  font-size: 11px;
  color: var(--app-primary);
  cursor: pointer;
  background: var(--app-primary-softer);
  border: 1px solid transparent;
  border-radius: 999px;
  transition: border-color 0.16s ease;

  &:hover:not(:disabled) {
    border-color: var(--app-primary);
  }

  &:disabled,
  &.missing {
    color: var(--app-text-3);
    cursor: not-allowed;
    background: var(--app-bg);
  }
}

.muted {
  color: var(--app-text-3);
}

.drawer-section {
  h4 {
    margin: 0 0 6px;
    font-size: 12px;
    color: var(--app-text-2);
  }
}

.gate-banner {
  padding: 9px 12px;
  border: 1px solid transparent;
  border-radius: 8px;

  &.fail {
    background: rgb(239 68 68 / 8%);
    border-color: rgb(239 68 68 / 30%);
  }

  &.pass {
    font-weight: 600;
    color: #15803d;
    background: rgb(22 163 74 / 10%);
    border-color: rgb(22 163 74 / 25%);
  }
}

.gate-banner-title {
  font-size: 12.5px;
  font-weight: 700;
  color: #b42318;
}

.gate-banner-desc {
  margin: 4px 0 7px;
  font-size: 11.5px;
  line-height: 1.5;
  color: #b42318;
}

.gate-task-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.gate-task {
  padding: 4px 8px;
  font-size: 11px;
  color: #b42318;
  text-align: left;
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid rgb(239 68 68 / 25%);
  border-radius: 6px;

  &:hover {
    border-color: #ef4444;
  }

  &.current {
    font-weight: 700;
    box-shadow: 0 0 0 1px rgb(239 68 68 / 45%);
  }
}

.gate-empty {
  font-size: 11px;
  color: var(--app-text-3);
}

.task-output {
  max-height: 320px;
  margin: 0;
  padding: 10px 12px;
  overflow: auto;
  font-family: inherit;
  font-size: 12px;
  line-height: 1.65;
  color: var(--app-text-1);
  word-break: break-word;
  white-space: pre-wrap;
  background: var(--app-bg);
  border-radius: 8px;

  &.error {
    color: #b42318;
  }

  &.empty {
    color: var(--app-text-3);
  }
}

.spin {
  animation: spin 1s linear infinite;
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

@media (max-width: 960px) {
  .board-body {
    flex-direction: column;
  }

  .team-list {
    flex: 0 0 auto;
    max-height: 240px;
  }

  .lanes {
    overflow-x: auto;
  }

  .lane {
    min-width: 230px;
  }
}
</style>
