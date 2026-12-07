<template>
  <el-dialog
    v-model="visible"
    width="min(960px, 94vw)"
    class="usage-dialog"
    align-center
    :show-close="false"
  >
    <template #header>
      <div class="ud-head">
        <span class="ud-head-icon">
          <el-icon :size="19"><DataLine /></el-icon>
        </span>
        <div class="ud-head-text">
          <h3>Token 用量统计</h3>
          <p>近 {{ stats?.range_days ?? 14 }} 天模型调用与 token 消耗</p>
        </div>
        <div class="ud-head-right">
          <span class="ud-updated">更新于 {{ updatedTime }}</span>
          <el-tooltip content="刷新" placement="top">
            <button class="ud-icon-btn" @click="emit('refresh')">
              <el-icon :size="14"><Refresh /></el-icon>
            </button>
          </el-tooltip>
          <button class="ud-icon-btn" @click="visible = false">
            <el-icon :size="14"><Close /></el-icon>
          </button>
        </div>
      </div>
    </template>

    <div v-loading="loading" class="ud-body">
      <div class="ud-cards">
        <div class="ud-card ud-card-primary">
          <span class="ud-card-label">今日 Tokens</span>
          <strong class="ud-card-value">{{ full(today.total_tokens) }}</strong>
          <span class="ud-card-sub">
            输入 {{ full(today.prompt_tokens) }} · 输出 {{ full(today.completion_tokens) }}
          </span>
        </div>
        <div class="ud-card">
          <span class="ud-card-label">今日调用</span>
          <strong class="ud-card-value">{{ today.calls }}<small> 次</small></strong>
          <span class="ud-card-sub">
            {{ today.calls ? `平均 ${full(Math.round(today.total_tokens / today.calls))} tokens/次` : '今天还没有调用' }}
          </span>
        </div>
        <div class="ud-card">
          <span class="ud-card-label">近 {{ stats?.range_days ?? 14 }} 天</span>
          <strong class="ud-card-value">{{ full(total.total_tokens) }}</strong>
          <span class="ud-card-sub">累计 {{ total.calls }} 次调用</span>
        </div>
      </div>

      <section class="ud-section">
        <header class="ud-section-head">
          <h4>每日用量趋势</h4>
          <div class="ud-legend">
            <span><i class="in" />输入</span>
            <span><i class="out" />输出</span>
          </div>
        </header>
        <div v-if="hasData" class="ud-chart">
          <div v-for="d in byDay" :key="d.date" class="ud-chart-col" :title="chartTip(d)">
            <div class="ud-chart-bar">
              <i
                v-if="d.completion_tokens"
                class="out"
                :style="{ height: barHeight(d.completion_tokens) }"
              />
              <i
                v-if="d.prompt_tokens"
                class="in"
                :style="{ height: barHeight(d.prompt_tokens) }"
              />
            </div>
            <span class="ud-chart-date">{{ shortDate(d.date) }}</span>
          </div>
        </div>
        <div v-else class="ud-empty">
          <el-icon :size="26"><DataLine /></el-icon>
          <p>暂无用量数据</p>
          <span>发起一次对话后，这里会自动统计每次模型请求的 token 消耗</span>
        </div>
      </section>

      <div class="ud-columns">
        <section class="ud-section">
          <header class="ud-section-head"><h4>模型分布</h4></header>
          <ul class="ud-rank">
            <li v-for="m in byModel" :key="m.model">
              <span class="ud-rank-name" :title="m.model">{{ m.model }}</span>
              <span class="ud-rank-bar"><i :style="{ width: share(m.total_tokens, maxModel) }" /></span>
              <span class="ud-rank-val">{{ compact(m.total_tokens) }}</span>
            </li>
            <li v-if="!byModel.length" class="ud-rank-empty">暂无数据</li>
          </ul>
        </section>

        <section v-if="isAdmin" class="ud-section">
          <header class="ud-section-head">
            <h4>用户排行</h4>
            <span class="ud-section-hint">管理员可见全部用户</span>
          </header>
          <ul class="ud-rank">
            <li v-for="u in byUser" :key="u.user">
              <span class="ud-rank-name" :title="u.user">{{ u.user }}</span>
              <span class="ud-rank-bar soft"><i :style="{ width: share(u.total_tokens, maxUser) }" /></span>
              <span class="ud-rank-val">{{ compact(u.total_tokens) }}</span>
            </li>
            <li v-if="!byUser.length" class="ud-rank-empty">暂无数据</li>
          </ul>
        </section>

        <section v-if="isAdmin" class="ud-section">
          <header class="ud-section-head">
            <h4>智能体用量排行</h4>
            <span class="ud-section-hint">对外 API / 网页嵌入</span>
          </header>
          <ul class="ud-rank">
            <li v-for="a in byAgent" :key="a.agent_id">
              <span class="ud-rank-name" :title="a.agent">🧩 {{ a.agent }}</span>
              <span class="ud-rank-bar soft"><i :style="{ width: share(a.total_tokens, maxAgent) }" /></span>
              <span class="ud-rank-val">{{ compact(a.total_tokens) }}</span>
            </li>
            <li v-if="!byAgent.length" class="ud-rank-empty">暂无对外调用</li>
          </ul>
        </section>

        <section class="ud-section">
          <header class="ud-section-head"><h4>会话排行</h4></header>
          <ul class="ud-rank">
            <li v-for="s in bySession" :key="s.session_id">
              <span class="ud-rank-name" :title="s.title">{{ s.title }}</span>
              <span class="ud-rank-bar soft"><i :style="{ width: share(s.total_tokens, maxSession) }" /></span>
              <span class="ud-rank-val">{{ compact(s.total_tokens) }}</span>
            </li>
            <li v-if="!bySession.length" class="ud-rank-empty">暂无数据</li>
          </ul>
        </section>
      </div>

      <section class="ud-section">
        <header class="ud-section-head">
          <h4>最近调用</h4>
          <span class="ud-section-hint">最多展示最近 {{ recent.length }} 次</span>
        </header>
        <ul class="ud-recent">
          <li v-for="(r, idx) in recent" :key="`${r.run_id}-${idx}`">
            <span class="ud-recent-time">{{ clock(r.time) }}</span>
            <span class="ud-recent-title" :title="r.session_title">{{ r.session_title }}</span>
            <span class="ud-recent-model">{{ r.model }}</span>
            <span class="ud-recent-tokens">
              <em>↑{{ compact(r.prompt_tokens) }}</em>
              <em>↓{{ compact(r.completion_tokens) }}</em>
              <strong>{{ compact(r.total_tokens) }}</strong>
            </span>
          </li>
          <li v-if="!recent.length" class="ud-rank-empty">暂无调用记录</li>
        </ul>
      </section>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Close, DataLine, Refresh } from '@element-plus/icons-vue'
import type { UsageBucket, UsageStats } from '@/types'

const props = defineProps<{
  modelValue: boolean
  stats: UsageStats | null
  loading?: boolean
}>()
const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'refresh'): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v)
})

const ZERO: UsageBucket = { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0, calls: 0 }
const today = computed(() => props.stats?.today ?? { date: '', ...ZERO })
const total = computed(() => props.stats?.total ?? { ...ZERO })
const byDay = computed(() => props.stats?.by_day ?? [])
const byModel = computed(() => props.stats?.by_model ?? [])
const bySession = computed(() => props.stats?.by_session ?? [])
const byUser = computed(() => props.stats?.by_user ?? [])
const byAgent = computed(() => props.stats?.by_agent ?? [])
const isAdmin = computed(() => props.stats?.is_admin === true)
const recent = computed(() => props.stats?.recent ?? [])
const hasData = computed(() => total.value.total_tokens > 0)
const maxDay = computed(() => Math.max(1, ...byDay.value.map((d) => d.total_tokens)))
const maxModel = computed(() => Math.max(1, ...byModel.value.map((m) => m.total_tokens)))
const maxSession = computed(() => Math.max(1, ...bySession.value.map((s) => s.total_tokens)))
const maxUser = computed(() => Math.max(1, ...byUser.value.map((u) => u.total_tokens)))
const maxAgent = computed(() => Math.max(1, ...byAgent.value.map((a) => a.total_tokens)))
const updatedTime = computed(() => {
  const iso = props.stats?.updated_at
  if (!iso) return '--:--'
  const d = new Date(iso)
  return isNaN(d.getTime())
    ? '--:--'
    : d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })
})

function barHeight(tokens: number) {
  return `${Math.max(3, (tokens / maxDay.value) * 100)}%`
}

function share(tokens: number, max: number) {
  return `${Math.max(2, (tokens / max) * 100)}%`
}

function full(n: number) {
  return (n || 0).toLocaleString('zh-CN')
}

function compact(n: number) {
  if (!n) return '0'
  if (n < 10000) return n.toLocaleString('zh-CN')
  if (n < 1000000) return `${(n / 1000).toFixed(1)}k`
  return `${(n / 1000000).toFixed(2)}M`
}

function shortDate(date: string) {
  return date.slice(5)
}

function clock(iso: string) {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return '--:--'
  return d.toLocaleTimeString('zh-CN', {
    hour12: false,
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}

function chartTip(d: UsageBucket & { date: string }) {
  return `${d.date} · 合计 ${full(d.total_tokens)} tokens（输入 ${full(d.prompt_tokens)} / 输出 ${full(d.completion_tokens)}）`
}
</script>

<style scoped lang="scss">
.ud-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-right: 6px;

  .ud-head-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 38px;
    height: 38px;
    color: #fff;
    background: linear-gradient(135deg, #5d87ff 0%, #7c5cfc 100%);
    border-radius: 11px;
    box-shadow: 0 6px 16px rgb(93 135 255 / 30%);
    flex-shrink: 0;
  }

  .ud-head-text {
    flex: 1;
    min-width: 0;

    h3 {
      margin: 0;
      font-size: 15.5px;
      font-weight: 700;
      color: var(--app-text-1);
    }

    p {
      margin: 2px 0 0;
      font-size: 11.5px;
      color: var(--app-text-3);
    }
  }

  .ud-head-right {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .ud-updated {
    font-size: 11px;
    color: var(--app-text-3);
  }

  .ud-icon-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    color: var(--app-text-3);
    cursor: pointer;
    background: transparent;
    border: 1px solid var(--app-border);
    border-radius: 7px;
    transition: all 0.16s;

    &:hover {
      color: var(--app-primary);
      background: var(--app-primary-softer);
      border-color: rgb(93 135 255 / 40%);
    }
  }
}

.ud-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  max-height: 68vh;
  padding: 2px 2px 4px;
  overflow-y: auto;
}

.ud-cards {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.ud-card {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 14px 16px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 12px;

  .ud-card-label {
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  .ud-card-value {
    font-size: 23px;
    font-weight: 750;
    line-height: 1.15;
    color: var(--app-text-1);
    font-variant-numeric: tabular-nums;

    small {
      font-size: 12px;
      font-weight: 500;
      color: var(--app-text-3);
    }
  }

  .ud-card-sub {
    font-size: 11px;
    color: var(--app-text-2);
  }

  &.ud-card-primary {
    background: linear-gradient(135deg, #5d87ff 0%, #7c5cfc 100%);
    border-color: transparent;
    box-shadow: 0 8px 20px rgb(93 135 255 / 24%);

    .ud-card-label,
    .ud-card-sub {
      color: rgb(255 255 255 / 78%);
    }

    .ud-card-value {
      color: #fff;
    }
  }
}

.ud-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px 14px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
}

.ud-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;

  h4 {
    margin: 0;
    font-size: 12.5px;
    font-weight: 650;
    color: var(--app-text-1);
  }

  .ud-section-hint {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.ud-legend {
  display: flex;
  gap: 12px;
  font-size: 11px;
  color: var(--app-text-3);

  span {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }

  i {
    width: 8px;
    height: 8px;
    border-radius: 2px;

    &.in {
      background: #5d87ff;
    }

    &.out {
      background: #9b7bff;
    }
  }
}

.ud-chart {
  display: flex;
  align-items: flex-end;
  gap: 6px;
  height: 132px;
  padding-top: 6px;
}

.ud-chart-col {
  flex: 1;
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  align-items: center;
  gap: 6px;
  min-width: 0;

  &:hover .ud-chart-bar {
    background: rgb(93 135 255 / 12%);
  }
}

.ud-chart-bar {
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  width: 100%;
  max-width: 30px;
  height: 100%;
  border-radius: 5px 5px 3px 3px;
  overflow: hidden;
  transition: background 0.16s;

  i {
    display: block;
    width: 100%;
    border-radius: 3px 3px 0 0;

    &.out {
      background: linear-gradient(180deg, #b09bff 0%, #8b6cf5 100%);
    }

    &.in {
      background: linear-gradient(180deg, #7ea6ff 0%, #4f7bf0 100%);
    }
  }
}

.ud-chart-date {
  font-size: 10px;
  color: var(--app-text-3);
  white-space: nowrap;
}

.ud-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 26px 0 22px;
  color: var(--app-text-3);

  p {
    margin: 4px 0 0;
    font-size: 12.5px;
    color: var(--app-text-2);
  }

  span {
    font-size: 11px;
  }
}

.ud-columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.ud-rank {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0;
  margin: 0;
  list-style: none;

  li {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 11.5px;
  }

  .ud-rank-name {
    width: 108px;
    flex-shrink: 0;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
    color: var(--app-text-2);
  }

  .ud-rank-bar {
    flex: 1;
    height: 6px;
    overflow: hidden;
    background: var(--app-border);
    border-radius: 999px;

    i {
      display: block;
      height: 100%;
      border-radius: 999px;
      background: linear-gradient(90deg, #5d87ff, #9b7bff);
    }

    &.soft i {
      background: linear-gradient(90deg, #38c0fc, #5d87ff);
    }
  }

  .ud-rank-val {
    width: 56px;
    flex-shrink: 0;
    text-align: right;
    font-variant-numeric: tabular-nums;
    color: var(--app-text-1);
  }

  .ud-rank-empty {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.ud-recent {
  display: flex;
  flex-direction: column;
  padding: 0;
  margin: 0;
  list-style: none;

  li {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 7px 2px;
    font-size: 11.5px;

    & + li {
      border-top: 1px dashed var(--app-border);
    }
  }

  .ud-recent-time {
    width: 92px;
    flex-shrink: 0;
    color: var(--app-text-3);
    font-variant-numeric: tabular-nums;
  }

  .ud-recent-title {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
    color: var(--app-text-1);
  }

  .ud-recent-model {
    max-width: 150px;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
    padding: 1px 7px;
    font-size: 10.5px;
    color: var(--app-primary);
    background: var(--app-primary-softer);
    border-radius: 999px;
  }

  .ud-recent-tokens {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
    font-variant-numeric: tabular-nums;

    em {
      font-style: normal;
      color: var(--app-text-3);
    }

    strong {
      color: var(--app-text-1);
      font-weight: 650;
    }
  }
}
</style>
