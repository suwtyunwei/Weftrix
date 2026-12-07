<template>
  <div class="memory-view">
    <header class="memory-hero">
      <div class="hero-left">
        <span class="hero-icon"><el-icon><Collection /></el-icon></span>
        <div class="hero-text">
          <div class="hero-title">
            <h3>记忆</h3>
            <span class="status-chip" :class="prefs.enabled && policy.enabled ? 'on' : 'off'">
              <i class="status-dot" />
              {{ prefs.enabled ? (policy.enabled ? '已开启' : '个人已开 · 平台关闭') : '已关闭' }}
            </span>
          </div>
          <p>让 Agent 记住你的偏好与业务背景；默认关闭，开启后仅在相关对话中注入</p>
        </div>
      </div>
      <div class="hero-right">
        <div class="hero-stat">
          <strong>{{ items.length }}</strong>
          <span>全部记忆</span>
        </div>
        <div class="hero-stat">
          <strong>{{ autoCount }}</strong>
          <span>自动记录</span>
        </div>
        <div class="hero-stat">
          <strong>{{ policy.token_budget }}</strong>
          <span>Token 预算</span>
        </div>
        <el-button class="refresh-btn" :icon="Collection" @click="openCenter">记忆中心</el-button>
        <el-button class="refresh-btn" :icon="Refresh" circle :loading="loading" @click="load" />
      </div>
    </header>

    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon soft"><el-icon><SetUp /></el-icon></span>
          <div class="panel-text">
            <strong>我的记忆偏好</strong>
            <small>个人开关；平台总策略关闭时仍不会生效</small>
          </div>
        </div>
        <el-switch v-model="prefs.enabled" :loading="saving" @change="onToggleEnabled" />
      </div>

      <div class="strategy-grid" :class="{ muted: !prefs.enabled }">
        <div class="strategy-card">
          <div class="strategy-top">
            <span class="strat-icon auto"><el-icon><MagicStick /></el-icon></span>
            <el-switch
              v-model="prefs.auto_capture"
              size="small"
              :disabled="!prefs.enabled"
              :loading="saving"
              @change="onToggleCapture"
            />
          </div>
          <strong>自动记录</strong>
          <small>从你的消息中提取「记住…」「以后…」「我的…」等偏好与事实</small>
        </div>
        <div class="strategy-card">
          <div class="strategy-top">
            <span class="strat-icon limit"><el-icon><Coin /></el-icon></span>
            <el-input-number
              v-model="prefs.token_budget"
              :min="0"
              :max="8000"
              :step="100"
              :disabled="!prefs.enabled"
              size="small"
              controls-position="right"
              class="limit-input"
              @change="onPrefsChange"
            />
          </div>
          <strong>个人 Token 预算</strong>
          <small>0 表示跟随平台；个人只能收敛、不能超过平台预算</small>
        </div>
        <div class="strategy-card">
          <div class="strategy-top">
            <span class="strat-icon limit"><el-icon><Aim /></el-icon></span>
            <el-input-number
              v-model="prefs.max_recall"
              :min="0"
              :max="50"
              :disabled="!prefs.enabled"
              size="small"
              controls-position="right"
              class="limit-input"
              @change="onPrefsChange"
            />
          </div>
          <strong>个人最大召回</strong>
          <small>0 表示跟随平台；作为单轮召回条数的保护上限</small>
        </div>
      </div>

      <div class="panel-tip">
        <el-icon><InfoFilled /></el-icon>
        记忆仅对当前账号生效；注入内容以「本轮要求优先」为约束，不会覆盖你的显式指令
      </div>
    </section>

    <!-- 平台运行策略：管理员可写，普通用户只读 -->
    <section class="panel policy-panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon soft"><el-icon><Setting /></el-icon></span>
          <div class="panel-text">
            <strong>平台运行策略</strong>
            <small>影响提取、审核、检索、Token 预算与生命周期；仅管理员可修改</small>
          </div>
        </div>
        <div class="policy-head-actions">
          <span class="policy-mode-chip">{{ isAdmin ? '管理员可编辑' : '只读' }}</span>
          <el-switch v-if="isAdmin" v-model="policy.enabled" :loading="policySaving" />
          <el-button v-if="isAdmin" type="primary" size="small" :loading="policySaving" @click="savePolicy">
            保存策略
          </el-button>
        </div>
      </div>

      <div v-if="isAdmin" class="policy-grid">
        <label class="policy-field">
          <span>自动提取</span>
          <el-select v-model="policy.auto_extract_mode" size="small">
            <el-option label="规则 + LLM 辅助" value="hybrid" />
            <el-option label="仅规则" value="rules" />
          </el-select>
        </label>
        <label class="policy-field">
          <span>自动整理</span>
          <el-switch v-model="policy.auto_organize" size="small" />
        </label>
        <label class="policy-field">
          <span>审核策略</span>
          <el-select v-model="policy.review_policy" size="small">
            <el-option label="低可信/冲突审核" value="low_confidence" />
            <el-option label="全部审核" value="all" />
            <el-option label="不审核" value="never" />
          </el-select>
        </label>
        <label class="policy-field">
          <span>低可信阈值</span>
          <el-input-number v-model="policy.review_threshold" :min="0" :max="1" :step="0.05" :precision="2" size="small" />
        </label>
        <label class="policy-field">
          <span>检索模式</span>
          <el-select v-model="policy.retrieval_mode" size="small">
            <el-option label="混合检索" value="hybrid" />
            <el-option label="向量检索" value="embedding" />
            <el-option label="关键词" value="keyword" />
          </el-select>
        </label>
        <label class="policy-field">
          <span>相关性阈值</span>
          <el-input-number v-model="policy.score_threshold" :min="0" :max="1" :step="0.05" :precision="2" size="small" />
        </label>
        <label class="policy-field">
          <span>Token 预算</span>
          <el-input-number v-model="policy.token_budget" :min="100" :max="8000" :step="100" size="small" />
        </label>
        <label class="policy-field">
          <span>最大召回</span>
          <el-input-number v-model="policy.max_recall" :min="1" :max="50" size="small" />
        </label>
        <label class="policy-field">
          <span>记忆权限范围</span>
          <el-select v-model="policy.permission_scope" size="small">
            <el-option label="仅个人私有" value="private" />
            <el-option label="允许 Agent 专属" value="agent" />
            <el-option label="允许团队共享" value="team" />
          </el-select>
        </label>
        <label class="policy-field">
          <span>保留天数</span>
          <el-input-number v-model="policy.lifecycle_days" :min="0" :max="3650" size="small" />
        </label>
        <label class="policy-field">
          <span>提取模型 ID</span>
          <el-input v-model="policy.extraction_model_id" size="small" placeholder="留空使用当前运行模型" />
        </label>
        <label class="policy-field">
          <span>Embedding 模型 ID</span>
          <el-input v-model="policy.embedding_model_id" size="small" placeholder="留空自动选择" />
        </label>
      </div>

      <div v-else class="policy-summary">
        <span class="summary-chip">{{ policy.enabled ? '平台已开启' : '平台已关闭' }}</span>
        <span class="summary-chip">提取 {{ policy.auto_extract_mode === 'hybrid' ? '规则 + LLM' : '仅规则' }}</span>
        <span class="summary-chip">检索 {{ policy.retrieval_mode }}</span>
        <span class="summary-chip">预算 {{ policy.token_budget }} tokens</span>
        <span class="summary-chip">召回上限 {{ policy.max_recall }}</span>
        <span class="summary-chip">保留 {{ policy.lifecycle_days }} 天</span>
      </div>

      <div class="panel-tip">
        <el-icon><InfoFilled /></el-icon>
        平台策略与个人偏好叠加生效：个人只能收敛预算与召回数量，不能放大平台上限
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon soft"><el-icon><Files /></el-icon></span>
          <div class="panel-text">
            <strong>我的记忆</strong>
            <small>共 {{ items.length }} 条 · 自动 {{ autoCount }} · 手动 {{ manualCount }}</small>
          </div>
        </div>
        <el-button
          v-if="items.length"
          text
          type="danger"
          size="small"
          :icon="Delete"
          :loading="clearing"
          @click="onClear"
        >
          清空全部
        </el-button>
      </div>

      <div class="composer">
        <el-input
          v-model="draft"
          type="textarea"
          :rows="2"
          maxlength="500"
          show-word-limit
          resize="none"
          placeholder="例如：我负责支付系统的稳定性；默认使用 Python 写脚本"
          @keydown.ctrl.enter="onCreate"
        />
        <div class="composer-bar">
          <div class="composer-left">
            <el-select v-model="draftCategory" size="small" class="cat-select">
              <el-option label="偏好" value="preference" />
              <el-option label="事实" value="fact" />
              <el-option label="指令" value="instruction" />
            </el-select>
            <span class="hint-key">Ctrl + Enter 快速添加</span>
          </div>
          <el-button
            type="primary"
            size="small"
            :icon="Plus"
            :loading="creating"
            :disabled="!draft.trim()"
            @click="onCreate"
          >
            添加记忆
          </el-button>
        </div>
      </div>

      <div v-if="items.length" class="filter-row">
        <button
          v-for="tab in filterTabs"
          :key="tab.key"
          type="button"
          class="filter-chip"
          :class="{ active: filter === tab.key }"
          @click="filter = tab.key"
        >
          {{ tab.label }}
          <em>{{ tab.count }}</em>
        </button>
      </div>

      <div v-if="loading" class="state-box">
        <el-icon class="is-loading"><Loading /></el-icon>
        <span>加载中…</span>
      </div>
      <div v-else-if="!items.length" class="state-box empty">
        <el-icon class="state-icon"><Collection /></el-icon>
        <strong>还没有记忆</strong>
        <span>开启上方开关后对话会自动积累，也可以在输入框手动添加</span>
      </div>
      <div v-else-if="!filteredItems.length" class="state-box empty compact">
        <el-icon class="state-icon"><Collection /></el-icon>
        <strong>该分类下暂无记忆</strong>
        <span>切换其他分类，或在上方添加一条</span>
      </div>
      <ul v-else class="memory-list">
        <li
          v-for="item in filteredItems"
          :key="item.id"
          class="memory-item"
          :class="`cat-${item.category}`"
        >
          <div class="item-main">
            <div class="item-content">{{ item.content }}</div>
            <div class="item-meta">
              <span class="cat-chip">{{ categoryLabel(item.category) }}</span>
              <span class="source-chip">{{ item.source === 'auto' ? '自动记录' : '手动添加' }}</span>
              <span class="meta-text">
                <el-icon><Clock /></el-icon>{{ formatTime(item.created_at) }}
              </span>
              <span v-if="item.hits" class="hit-chip">命中 {{ item.hits }} 次</span>
            </div>
          </div>
          <el-button
            :icon="Delete"
            text
            size="small"
            class="del-btn"
            aria-label="删除记忆"
            @click="onDelete(item)"
          />
        </li>
      </ul>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Aim,
  Clock,
  Coin,
  Collection,
  Delete,
  Files,
  InfoFilled,
  Loading,
  MagicStick,
  Plus,
  Refresh,
  SetUp,
  Setting
} from '@element-plus/icons-vue'
import {
  clearMemoryItems,
  createMemoryItem,
  deleteMemoryItem,
  getMemoryPolicy,
  getMemoryPreferences,
  listMemoryItems,
  updateMemoryPolicy,
  updateMemoryPreferences,
  type MemoryCategory,
  type MemoryItem,
  type MemoryPolicy,
  type MemoryPreference
} from '@/api/memory'
import { fetchMe } from '@/api/auth'

type FilterKey = 'all' | MemoryCategory

const router = useRouter()
const loading = ref(false)
const saving = ref(false)
const policySaving = ref(false)
const creating = ref(false)
const clearing = ref(false)
const isAdmin = ref(false)

const prefs = reactive<MemoryPreference>({
  enabled: true,
  auto_capture: true,
  token_budget: 0,
  max_recall: 0
})
const policy = reactive<MemoryPolicy>({
  enabled: false,
  auto_capture: true,
  inject_limit: 12,
  auto_extract_mode: 'hybrid',
  auto_organize: true,
  review_policy: 'low_confidence',
  review_threshold: 0.6,
  retrieval_mode: 'hybrid',
  token_budget: 800,
  max_recall: 12,
  score_threshold: 0.15,
  permission_scope: 'private',
  lifecycle_days: 180,
  extraction_model_id: '',
  embedding_model_id: ''
})
const items = ref<MemoryItem[]>([])
const draft = ref('')
const draftCategory = ref<MemoryCategory>('fact')
const filter = ref<FilterKey>('all')

const CATEGORY_LABEL: Record<MemoryCategory, string> = {
  preference: '偏好',
  fact: '事实',
  instruction: '指令'
}

const FILTERS: { key: FilterKey; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'preference', label: '偏好' },
  { key: 'fact', label: '事实' },
  { key: 'instruction', label: '指令' }
]

const autoCount = computed(() => items.value.filter((x) => x.source === 'auto').length)
const manualCount = computed(() => items.value.length - autoCount.value)

const filterTabs = computed(() =>
  FILTERS.map((tab) => ({
    ...tab,
    count:
      tab.key === 'all'
        ? items.value.length
        : items.value.filter((x) => x.category === tab.key).length
  }))
)

const filteredItems = computed(() =>
  filter.value === 'all' ? items.value : items.value.filter((x) => x.category === filter.value)
)

function categoryLabel(category: string) {
  return CATEGORY_LABEL[category as MemoryCategory] ?? category
}

function formatTime(value: string) {
  if (!value) return ''
  // 后端返回 UTC 时间且不带时区标识，补 Z 后再按本地时区展示
  const normalized = /[zZ]|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`
}

async function load() {
  loading.value = true
  try {
    const [list, policyRes, prefRes, meRes] = await Promise.all([
      listMemoryItems(),
      getMemoryPolicy(),
      getMemoryPreferences(),
      fetchMe()
    ])
    items.value = list.data
    Object.assign(policy, policyRes.data)
    Object.assign(prefs, prefRes.data)
    isAdmin.value = Boolean(meRes.data?.is_superuser || meRes.data?.permissions?.includes('memory.admin'))
  } catch {
    ElMessage.error('加载记忆配置失败')
  } finally {
    loading.value = false
  }
}

async function persistConfig() {
  saving.value = true
  try {
    const prefRes = await updateMemoryPreferences({
      enabled: prefs.enabled,
      auto_capture: prefs.auto_capture,
      token_budget: prefs.token_budget,
      max_recall: prefs.max_recall
    })
    Object.assign(prefs, prefRes.data)
    return true
  } catch {
    ElMessage.error('保存失败，请重试')
    return false
  } finally {
    saving.value = false
  }
}

async function onToggleEnabled() {
  const ok = await persistConfig()
  if (!ok) {
    prefs.enabled = !prefs.enabled
    return
  }
  ElMessage.success(prefs.enabled ? '个人记忆已开启' : '个人记忆已关闭')
}

async function onToggleCapture() {
  const ok = await persistConfig()
  if (!ok) prefs.auto_capture = !prefs.auto_capture
}

async function onPrefsChange() {
  saving.value = true
  try {
    const res = await updateMemoryPreferences({
      enabled: prefs.enabled,
      auto_capture: prefs.auto_capture,
      token_budget: prefs.token_budget,
      max_recall: prefs.max_recall
    })
    Object.assign(prefs, res.data)
    ElMessage.success('个人记忆偏好已保存')
  } catch {
    ElMessage.error('保存失败，请重试')
  } finally {
    saving.value = false
  }
}

async function savePolicy() {
  policySaving.value = true
  try {
    const res = await updateMemoryPolicy({
      enabled: policy.enabled,
      auto_capture: policy.auto_capture,
      inject_limit: policy.inject_limit,
      auto_extract_mode: policy.auto_extract_mode,
      auto_organize: policy.auto_organize,
      review_policy: policy.review_policy,
      review_threshold: policy.review_threshold,
      retrieval_mode: policy.retrieval_mode,
      token_budget: policy.token_budget,
      max_recall: policy.max_recall,
      score_threshold: policy.score_threshold,
      permission_scope: policy.permission_scope,
      lifecycle_days: policy.lifecycle_days,
      extraction_model_id: policy.extraction_model_id,
      embedding_model_id: policy.embedding_model_id
    })
    Object.assign(policy, res.data)
    ElMessage.success('平台记忆策略已保存，将影响后续所有对话')
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || '保存失败，请确认管理员权限')
  } finally {
    policySaving.value = false
  }
}

function openCenter() {
  router.push('/memory-center')
}

async function onCreate() {
  const content = draft.value.trim()
  if (!content) return
  creating.value = true
  try {
    const res = await createMemoryItem(content, draftCategory.value)
    items.value = [res.data, ...items.value]
    draft.value = ''
    filter.value = 'all'
    ElMessage.success('已添加记忆')
  } catch (err: any) {
    const detail = err?.response?.data?.detail
    ElMessage.error(detail || '添加失败')
  } finally {
    creating.value = false
  }
}

async function onDelete(item: MemoryItem) {
  try {
    await deleteMemoryItem(item.id)
    items.value = items.value.filter((x) => x.id !== item.id)
    ElMessage.success('已删除')
  } catch {
    ElMessage.error('删除失败')
  }
}

async function onClear() {
  try {
    await ElMessageBox.confirm('清空后不可恢复，确定删除当前账号的全部记忆？', '清空记忆', {
      confirmButtonText: '清空',
      cancelButtonText: '取消',
      type: 'warning'
    })
  } catch {
    return
  }
  clearing.value = true
  try {
    await clearMemoryItems()
    items.value = []
    filter.value = 'all'
    ElMessage.success('已清空')
  } catch {
    ElMessage.error('清空失败')
  } finally {
    clearing.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.memory-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px 4px;
  --mem-accent: #4f6ef7;
}

/* ---------- 头部 ---------- */
.memory-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 18px 20px;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  background:
    radial-gradient(120% 150% at 0% 0%, color-mix(in srgb, var(--mem-accent) 12%, transparent) 0%, transparent 58%),
    var(--app-surface);
}

.hero-left {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}

.hero-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  flex: none;
  border-radius: 13px;
  font-size: 22px;
  color: #fff;
  background: linear-gradient(135deg, #4f6ef7 0%, #22b8cf 100%);
  box-shadow: 0 8px 20px -10px rgba(79, 110, 247, 0.7);
}

.hero-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.hero-title h3 {
  margin: 0;
  font-size: 17px;
  font-weight: 650;
  color: var(--app-text-1);
  letter-spacing: 0.2px;
}

.hero-text p {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.55;
  color: var(--app-text-3);
}

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 24px;
  padding: 0 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border: 1px solid transparent;
  transition: all 0.2s ease;
}

.status-chip.on {
  color: #16a34a;
  background: rgba(22, 163, 74, 0.1);
  border-color: rgba(22, 163, 74, 0.22);
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.status-chip.on .status-dot {
  box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.16);
}

.hero-right {
  display: flex;
  align-items: center;
  gap: 18px;
  flex: none;
}

.hero-stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 54px;
}

.hero-stat strong {
  font-size: 18px;
  font-weight: 650;
  line-height: 1.1;
  color: var(--app-text-1);
  font-variant-numeric: tabular-nums;
}

.hero-stat span {
  font-size: 11px;
  color: var(--app-text-3);
}

.hero-stat + .hero-stat {
  padding-left: 18px;
  border-left: 1px solid var(--app-border);
}

.refresh-btn {
  margin-left: 2px;
}

/* ---------- 卡片 ---------- */
.panel {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  background: var(--app-surface);
  overflow: hidden;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--app-border);
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.panel-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex: none;
  border-radius: 9px;
  font-size: 15px;
  color: var(--app-text-2);
  background: var(--app-surface-soft);
}

.panel-icon.soft {
  color: var(--mem-accent);
  background: color-mix(in srgb, var(--mem-accent) 10%, var(--app-surface-soft));
}

.panel-text strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-1);
}

.panel-text small {
  display: block;
  margin-top: 2px;
  font-size: 12px;
  color: var(--app-text-3);
}

/* ---------- 策略 ---------- */
.strategy-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  padding: 14px 16px;
  transition: opacity 0.2s ease;
}

.strategy-grid.muted {
  opacity: 0.55;
}

.strategy-card {
  padding: 13px 14px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-surface-soft);
  transition: border-color 0.18s ease, background 0.18s ease;
}

.strategy-card:hover {
  border-color: color-mix(in srgb, var(--mem-accent) 32%, var(--app-border));
}

.strategy-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 9px;
}

.strat-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  font-size: 15px;
}

.strat-icon.auto {
  color: #16a34a;
  background: rgba(22, 163, 74, 0.1);
}

.strat-icon.limit {
  color: var(--mem-accent);
  background: color-mix(in srgb, var(--mem-accent) 10%, transparent);
}

.limit-input {
  width: 96px;
}

/* ---------- 平台运行策略 ---------- */
.policy-head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.policy-mode-chip {
  padding: 2px 9px;
  font-size: 11px;
  color: #4f46e5;
  background: rgba(99, 102, 241, 0.1);
  border-radius: 999px;
}

.policy-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px 18px;
  padding: 16px;
}

.policy-field {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
  font-size: 12px;
  color: var(--app-text-2);
}

.policy-field > span {
  flex: none;
  white-space: nowrap;
}

.policy-field :deep(.el-select),
.policy-field :deep(.el-input) {
  width: 170px;
}

.policy-field :deep(.el-input-number) {
  width: 128px;
}

.policy-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 16px;
}

.summary-chip {
  padding: 5px 10px;
  font-size: 11.5px;
  color: var(--app-text-2);
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 8px;
}

@media (max-width: 1180px) {
  .strategy-grid,
  .policy-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 820px) {
  .strategy-grid,
  .policy-grid {
    grid-template-columns: 1fr;
  }

  .policy-field {
    justify-content: flex-start;
  }
}

.strategy-card strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-1);
}

.strategy-card small {
  display: block;
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.panel-tip {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 9px 18px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-top: 1px solid var(--app-border);
}

.panel-tip .el-icon {
  margin-top: 2px;
  flex: none;
}

/* ---------- 添加区 ---------- */
.composer {
  margin: 14px 16px 0;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-surface-soft);
  overflow: hidden;
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}

.composer:focus-within {
  border-color: color-mix(in srgb, var(--mem-accent) 55%, transparent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--mem-accent) 12%, transparent);
}

.composer :deep(.el-textarea__inner) {
  padding: 11px 12px 4px;
  background: transparent;
  box-shadow: none;
  border: none;
  font-size: 13px;
}

.composer :deep(.el-input__count) {
  background: transparent;
  font-size: 11px;
}

.composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-top: 1px solid var(--app-border);
}

.composer-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.cat-select {
  width: 100px;
}

.hint-key {
  font-size: 11px;
  color: var(--app-text-3);
  white-space: nowrap;
}

/* ---------- 筛选 ---------- */
.filter-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 14px 16px 0;
}

.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 11px;
  border-radius: 999px;
  border: 1px solid var(--app-border);
  background: var(--app-surface-soft);
  color: var(--app-text-2);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.18s ease, background 0.18s ease, color 0.18s ease;
}

.filter-chip em {
  min-width: 16px;
  padding: 0 5px;
  font-style: normal;
  font-size: 11px;
  line-height: 16px;
  text-align: center;
  color: var(--app-text-3);
  background: color-mix(in srgb, var(--app-text-3) 15%, transparent);
  border-radius: 999px;
}

.filter-chip:hover {
  color: var(--app-text-1);
  border-color: color-mix(in srgb, var(--mem-accent) 35%, var(--app-border));
}

.filter-chip.active {
  color: var(--mem-accent);
  border-color: color-mix(in srgb, var(--mem-accent) 45%, transparent);
  background: color-mix(in srgb, var(--mem-accent) 10%, transparent);
}

.filter-chip.active em {
  color: #fff;
  background: var(--mem-accent);
}

/* ---------- 列表 ---------- */
.memory-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 320px;
  margin: 14px 16px 16px;
  padding: 0;
  list-style: none;
  overflow-y: auto;
}

.memory-list::-webkit-scrollbar {
  width: 6px;
}

.memory-list::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: var(--app-border);
}

.memory-item {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 12px 12px 12px 15px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-surface);
  transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}

.memory-item::before {
  content: '';
  position: absolute;
  left: 0;
  top: 12px;
  bottom: 12px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--cat-color, var(--app-border));
}

.memory-item.cat-preference {
  --cat-color: #16a34a;
}

.memory-item.cat-fact {
  --cat-color: #2563eb;
}

.memory-item.cat-instruction {
  --cat-color: #d97706;
}

.memory-item:hover {
  border-color: color-mix(in srgb, var(--mem-accent) 30%, var(--app-border));
  box-shadow: 0 8px 18px -16px rgba(15, 23, 42, 0.45);
  transform: translateY(-1px);
}

.item-main {
  flex: 1;
  min-width: 0;
}

.item-content {
  font-size: 13px;
  line-height: 1.55;
  color: var(--app-text-1);
  word-break: break-word;
}

.item-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  margin-top: 8px;
}

.cat-chip {
  padding: 0 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 500;
  line-height: 19px;
  color: var(--cat-color, var(--app-text-3));
  background: color-mix(in srgb, var(--cat-color, #999) 12%, transparent);
}

.source-chip {
  padding: 0 7px;
  border-radius: 6px;
  font-size: 11px;
  line-height: 19px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
}

.hit-chip {
  padding: 0 7px;
  border-radius: 6px;
  font-size: 11px;
  line-height: 19px;
  color: #b45309;
  background: rgba(217, 119, 6, 0.12);
}

.meta-text {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  color: var(--app-text-3);
}

.del-btn {
  flex: none;
  opacity: 0.45;
  transition: opacity 0.18s ease;
}

.memory-item:hover .del-btn {
  opacity: 1;
}

/* ---------- 空态 ---------- */
.state-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin: 14px 16px 16px;
  padding: 26px 16px;
  border: 1px dashed var(--app-border);
  border-radius: 12px;
  font-size: 12px;
  color: var(--app-text-3);
  text-align: center;
}

.state-box.empty {
  background: var(--app-surface-soft);
}

.state-box.compact {
  padding: 20px 16px;
}

.state-box strong {
  font-size: 13px;
  font-weight: 500;
  color: var(--app-text-2);
}

.state-box .state-icon {
  font-size: 22px;
  opacity: 0.55;
}

/* ---------- 窄屏 ---------- */
@media (max-width: 820px) {
  .memory-hero {
    flex-direction: column;
    align-items: flex-start;
  }

  .hero-right {
    width: 100%;
    justify-content: space-between;
  }

  .strategy-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 560px) {
  .hero-right {
    flex-wrap: wrap;
    gap: 12px;
  }

  .hero-stat + .hero-stat {
    padding-left: 12px;
  }

  .composer-bar {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
