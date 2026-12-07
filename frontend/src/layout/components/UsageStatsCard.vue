<template>
  <div>
    <el-tooltip v-if="collapsed" content="Token 用量统计" placement="right">
      <div class="usage-mini" @click="openDialog">
        <el-icon :size="15"><DataLine /></el-icon>
        <span>{{ stats ? compact(stats.today.total_tokens) : '—' }}</span>
      </div>
    </el-tooltip>
    <div v-else class="usage-card" @click="openDialog">
      <div class="usage-card-head">
        <span class="usage-card-label">
          <el-icon :size="13"><DataLine /></el-icon>
          {{ stats?.is_admin ? '今日 Tokens（全平台）' : '今日 Tokens' }}
        </span>
        <el-icon class="usage-chevron"><ArrowDown /></el-icon>
      </div>
      <div class="usage-card-value">{{ stats ? compact(stats.today.total_tokens) : '—' }}</div>
      <div class="usage-card-sub">
        <template v-if="stats && stats.today.calls">
          <template v-if="stats.is_admin && userCount">
            {{ userCount }} 名用户 · {{ stats.today.calls }} 次调用 · 输出
            {{ compact(stats.today.completion_tokens) }}
          </template>
          <template v-else>
            {{ stats.today.calls }} 次调用 · 输出 {{ compact(stats.today.completion_tokens) }}
          </template>
        </template>
        <template v-else>今日暂无用量</template>
      </div>
      <div class="usage-card-time">更新于 {{ updatedTime }} · 点击查看{{ stats?.is_admin ? '各用户' : '' }}明细</div>
    </div>

    <UsageStatsDialog
      v-model="visible"
      :stats="stats"
      :loading="loading"
      @refresh="load"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ArrowDown, DataLine } from '@element-plus/icons-vue'
import { getUsageStats } from '@/api/usage'
import type { UsageStats } from '@/types'
import UsageStatsDialog from './UsageStatsDialog.vue'

defineProps<{ collapsed?: boolean }>()

const stats = ref<UsageStats | null>(null)
const loading = ref(false)
const visible = ref(false)
let timer: ReturnType<typeof setInterval> | null = null

const updatedTime = computed(() => {
  const iso = stats.value?.updated_at
  if (!iso) return '--:--'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return '--:--'
  return d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })
})

/** 管理员视图下的用户数（含未归属旧数据归组） */
const userCount = computed(() => stats.value?.by_user?.length ?? 0)

onMounted(() => {
  load()
  timer = setInterval(load, 60000)
})

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})

async function load() {
  loading.value = true
  try {
    const res = await getUsageStats(14)
    stats.value = res.data
  } catch {
    // 统计失败不打断主流程，保持上次数据
  } finally {
    loading.value = false
  }
}

function openDialog() {
  visible.value = true
  load()
}

function compact(n: number) {
  if (!n) return '0'
  if (n < 10000) return n.toLocaleString('zh-CN')
  if (n < 1000000) return `${(n / 1000).toFixed(1)}k`
  return `${(n / 1000000).toFixed(2)}M`
}
</script>

<style scoped lang="scss">
.usage-card {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 9px 11px 8px;
  margin-bottom: 8px;
  cursor: pointer;
  background: linear-gradient(135deg, rgb(93 135 255 / 9%), rgb(124 92 252 / 6%));
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
  transition: border-color 0.16s, box-shadow 0.16s, transform 0.16s;

  &:hover {
    border-color: rgb(93 135 255 / 45%);
    box-shadow: 0 4px 14px rgb(93 135 255 / 12%);

    .usage-chevron {
      color: var(--app-primary);
    }
  }

  .usage-card-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .usage-card-label {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  .usage-chevron {
    font-size: 11px;
    color: var(--app-text-3);
    transition: color 0.16s;
  }

  .usage-card-value {
    font-size: 18px;
    font-weight: 700;
    line-height: 1.25;
    color: var(--app-text-1);
    font-variant-numeric: tabular-nums;
  }

  .usage-card-sub {
    font-size: 11px;
    color: var(--app-text-2);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .usage-card-time {
    margin-top: 2px;
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.usage-mini {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 8px 0;
  margin-bottom: 8px;
  cursor: pointer;
  color: var(--app-primary);
  background: var(--app-primary-softer);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
  font-size: 10px;
  transition: background 0.16s;

  &:hover {
    background: var(--app-primary-soft);
  }
}
</style>
