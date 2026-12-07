<template>
  <div class="memory-center">
    <!-- 顶部概览 -->
    <header class="mc-hero">
      <div class="mc-hero-main">
        <span class="mc-mark"><el-icon><Collection /></el-icon></span>
        <div class="mc-hero-text">
          <div class="mc-title-row">
            <h2>Memory Center</h2>
            <span class="mc-chip">智能记忆中心</span>
            <span v-if="overview && overview.pending" class="mc-chip warn">
              待审核 {{ overview.pending }}
            </span>
          </div>
          <p>让记忆真正参与 Agent 的长期学习：自动提取、混合检索、动态注入、生命周理与可视化治理。</p>
        </div>
      </div>
      <div class="mc-hero-actions">
        <el-button :icon="Refresh" :loading="loading" @click="refreshAll">刷新</el-button>
        <el-button type="primary" :icon="DataAnalysis" @click="switchTab('debug')">检索调试</el-button>
      </div>
    </header>

    <!-- 概览统计 -->
    <div class="mc-stats">
      <article class="mc-stat">
        <span class="mc-stat-icon blue"><el-icon><Files /></el-icon></span>
        <div><strong>{{ overview?.total ?? 0 }}</strong><small>有效记忆</small></div>
      </article>
      <article class="mc-stat">
        <span class="mc-stat-icon violet"><el-icon><Clock /></el-icon></span>
        <div><strong>{{ overview?.recent_7d ?? 0 }}</strong><small>近 7 天新增</small></div>
      </article>
      <article class="mc-stat">
        <span class="mc-stat-icon amber"><el-icon><Warning /></el-icon></span>
        <div><strong>{{ overview?.pending ?? 0 }}</strong><small>待审核</small></div>
      </article>
      <article class="mc-stat">
        <span class="mc-stat-icon green"><el-icon><MagicStick /></el-icon></span>
        <div><strong>{{ overview?.injected_7d ?? 0 }}</strong><small>近 7 天注入</small></div>
      </article>
      <article class="mc-stat">
        <span class="mc-stat-icon slate"><el-icon><Coin /></el-icon></span>
        <div><strong>{{ overview?.tokens_7d ?? 0 }}</strong><small>近 7 天 Token</small></div>
      </article>
    </div>

    <div class="mc-layout">
      <!-- 左侧分区 -->
      <aside class="mc-side">
        <nav class="mc-nav">
          <button
            v-for="tab in tabs"
            :key="tab.key"
            type="button"
            class="mc-nav-item"
            :class="{ active: activeTab === tab.key }"
            @click="switchTab(tab.key)"
          >
            <el-icon><component :is="tab.icon" /></el-icon>
            <span>{{ tab.label }}</span>
            <em v-if="tab.key === 'review' && overview?.pending">{{ overview.pending }}</em>
          </button>
        </nav>

        <section class="mc-status">
          <div class="mc-status-head">
            <span class="mc-status-title">记忆状态</span>
            <span class="mc-status-pill" :class="memoryStatus.tone">
              <i />{{ memoryStatus.text }}
            </span>
          </div>

          <div class="mc-status-metrics">
            <div>
              <strong>{{ activeCount }}</strong>
              <small>生效中</small>
            </div>
            <div>
              <strong>{{ pendingCount }}</strong>
              <small>待审核</small>
            </div>
            <div>
              <strong>{{ archivedCount }}</strong>
              <small>已归档</small>
            </div>
          </div>

          <div v-if="statusTotal" class="mc-status-bar" aria-hidden="true">
            <i class="ok" :style="{ width: statusPercent(activeCount) + '%' }" />
            <i class="warn" :style="{ width: statusPercent(pendingCount) + '%' }" />
            <i class="muted" :style="{ width: statusPercent(archivedCount) + '%' }" />
          </div>

          <p v-if="conflictCount" class="mc-status-alert">
            存在 {{ conflictCount }} 条冲突记忆
            <button type="button" @click="switchTab('review')">去处理</button>
          </p>

          <button type="button" class="mc-status-link" @click="openMemorySettings">
            <el-icon><Setting /></el-icon>
            <span>记忆设置</span>
            <el-icon class="arrow"><ArrowRight /></el-icon>
          </button>
        </section>
      </aside>

      <!-- 右侧内容 -->
      <section class="mc-content">
        <!-- 概览 -->
        <div v-if="activeTab === 'overview'" v-loading="loading" class="mc-panel">
          <div class="mc-panel-head">
            <div>
              <h3>记忆概览</h3>
              <p>按类型分布与最近新增，快速了解记忆库健康度。</p>
            </div>
            <el-button plain :icon="Box" @click="archiveExpired">归档过期</el-button>
          </div>

          <div class="mc-distribution">
            <div v-for="row in typeDistribution" :key="row.key" class="mc-dist-row">
              <span class="mc-dist-label">{{ row.label }}</span>
              <div class="mc-dist-bar">
                <i :style="{ width: row.percent + '%', background: row.color }" />
              </div>
              <span class="mc-dist-value">{{ row.count }}</span>
            </div>
          </div>

          <div class="mc-section-title">
            <span>最近新增</span>
            <button type="button" @click="switchTab('profile')">查看全部 <el-icon><ArrowRight /></el-icon></button>
          </div>
          <div v-if="overview?.latest?.length" class="mc-latest">
            <article v-for="item in overview.latest" :key="item.id" class="mc-latest-item">
              <span class="type-dot" :class="item.memory_type" />
              <div class="mc-latest-body">
                <p>{{ item.content }}</p>
                <small>
                  {{ typeLabel(item.memory_type) }} · {{ statusLabel(item.status) }} ·
                  {{ formatTime(item.created_at) }}
                </small>
              </div>
              <el-button link type="primary" @click="openDetail(item)">详情</el-button>
            </article>
          </div>
          <el-empty v-else description="暂无记忆，开启自动提取或手动添加后会显示在这里" />
        </div>

        <!-- 列表类分区 -->
        <div v-else-if="isListTab" v-loading="loading" class="mc-panel">
          <div class="mc-panel-head">
            <div>
              <h3>{{ currentTabLabel }}</h3>
              <p>{{ currentTabDesc }}</p>
            </div>
            <div class="mc-head-actions">
              <el-button
                v-if="activeTab === 'semantic' && selectedIds.length >= 2"
                type="primary"
                plain
                :icon="Connection"
                @click="mergeSelected"
              >
                合并所选（{{ selectedIds.length }}）
              </el-button>
              <el-button :icon="Plus" @click="openCreate">手动添加</el-button>
            </div>
          </div>

          <div class="mc-filters">
            <el-input
              v-model="filters.q"
              placeholder="搜索记忆内容"
              clearable
              :prefix-icon="Search"
              class="mc-search"
              @keyup.enter="reloadItems"
              @clear="reloadItems"
            />
            <el-select v-model="filters.scope" placeholder="作用域" clearable style="width: 128px" @change="reloadItems">
              <el-option label="个人私有" value="user" />
              <el-option label="Agent 专属" value="agent" />
              <el-option label="团队共享" value="team" />
            </el-select>
            <el-select v-model="filters.status" placeholder="状态" clearable style="width: 128px" @change="reloadItems">
              <el-option label="生效" value="active" />
              <el-option label="待审核" value="pending" />
              <el-option label="已归档" value="archived" />
              <el-option label="已拒绝" value="rejected" />
            </el-select>
            <el-date-picker
              v-if="activeTab === 'episodic'"
              v-model="dateRange"
              type="daterange"
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              value-format="YYYY-MM-DD"
              style="width: 260px"
              @change="reloadItems"
            />
            <el-button :icon="Search" @click="reloadItems">查询</el-button>
          </div>

          <div v-if="items.length" class="mc-list">
            <article v-for="item in items" :key="item.id" class="mc-item">
              <el-checkbox
                v-if="activeTab === 'semantic'"
                :model-value="selectedIds.includes(item.id)"
                @change="toggleSelect(item.id)"
              />
              <div class="mc-item-main">
                <div class="mc-item-top">
                  <span class="type-tag" :class="item.memory_type">{{ typeLabel(item.memory_type) }}</span>
                  <span class="status-tag" :class="item.status">{{ statusLabel(item.status) }}</span>
                  <span class="scope-tag">{{ scopeLabel(item.scope) }}</span>
                  <span v-if="item.conflict_with" class="conflict-tag">冲突待审</span>
                  <span class="mc-item-time">{{ formatTime(item.created_at) }}</span>
                </div>
                <p class="mc-item-content">{{ item.content }}</p>
                <div class="mc-item-meta">
                  <span>重要性 {{ percent(item.importance) }}</span>
                  <span>可信度 {{ percent(item.confidence) }}</span>
                  <span>命中 {{ item.hits }} 次</span>
                  <span v-if="item.source_ref">来源 {{ item.source_ref.slice(0, 8) }}</span>
                  <span v-if="item.review_note" class="review-note">{{ item.review_note }}</span>
                </div>
              </div>
              <div class="mc-item-actions">
                <el-button link type="primary" @click="openDetail(item)">详情</el-button>
                <el-button link @click="openEdit(item)">编辑</el-button>
                <el-button link @click="openVersions(item)">版本</el-button>
                <el-button link type="danger" @click="removeItem(item)">删除</el-button>
              </div>
            </article>
          </div>
          <el-empty v-else description="当前筛选条件下暂无记忆" />

          <div v-if="total > pageSize" class="mc-pager">
            <el-pagination
              v-model:current-page="page"
              :page-size="pageSize"
              :total="total"
              layout="prev, pager, next, total"
              background
              @current-change="loadItems"
            />
          </div>
        </div>

        <!-- 审核 -->
        <div v-else-if="activeTab === 'review'" v-loading="loading" class="mc-panel">
          <div class="mc-panel-head">
            <div>
              <h3>记忆审核</h3>
              <p>低可信、冲突与待确认记忆在此处理；通过后才会参与检索注入。</p>
            </div>
            <el-button :icon="Refresh" @click="reloadItems">刷新</el-button>
          </div>
          <div v-if="items.length" class="mc-list">
            <article v-for="item in items" :key="item.id" class="mc-item pending">
              <div class="mc-item-main">
                <div class="mc-item-top">
                  <span class="type-tag" :class="item.memory_type">{{ typeLabel(item.memory_type) }}</span>
                  <span class="status-tag pending">待审核</span>
                  <span v-if="item.conflict_with" class="conflict-tag">与既有记忆冲突</span>
                  <span class="mc-item-time">{{ formatTime(item.created_at) }}</span>
                </div>
                <p class="mc-item-content">{{ item.content }}</p>
                <div class="mc-item-meta">
                  <span>可信度 {{ percent(item.confidence) }}</span>
                  <span>重要性 {{ percent(item.importance) }}</span>
                  <span>{{ item.explicit ? '用户明确表达' : '模型推断' }}</span>
                  <span v-if="item.review_note" class="review-note">{{ item.review_note }}</span>
                </div>
              </div>
              <div class="mc-item-actions">
                <el-button link type="success" @click="review(item, 'approve')">通过</el-button>
                <el-button link type="danger" @click="review(item, 'reject')">拒绝</el-button>
                <el-button link @click="openEdit(item)">编辑</el-button>
                <el-button link @click="openVersions(item)">版本</el-button>
              </div>
            </article>
          </div>
          <el-empty v-else description="没有待审核记忆" />
        </div>

        <!-- 检索调试 -->
        <div v-else-if="activeTab === 'debug'" class="mc-panel">
          <div class="mc-panel-head">
            <div>
              <h3>检索调试</h3>
              <p>用真实问题验证召回、评分、权限过滤与 Token 预算；不会写入对话。</p>
            </div>
            <el-button :icon="Refresh" @click="loadLogs">刷新记录</el-button>
          </div>

          <div class="mc-debug-form">
            <el-input v-model="debugForm.q" placeholder="输入一个真实问题，例如：支付系统故障怎么排查？" clearable @keyup.enter="runDebug" />
            <div class="mc-debug-options">
              <el-select v-model="debugForm.mode" style="width: 130px">
                <el-option label="混合检索" value="hybrid" />
                <el-option label="向量检索" value="embedding" />
                <el-option label="关键词" value="keyword" />
              </el-select>
              <el-input-number v-model="debugForm.max_recall" :min="1" :max="50" size="small" />
              <span class="opt-label">最大召回</span>
              <el-input-number v-model="debugForm.token_budget" :min="100" :max="8000" :step="100" size="small" />
              <span class="opt-label">Token 预算</span>
              <el-input-number v-model="debugForm.threshold" :min="0" :max="1" :step="0.05" :precision="2" size="small" />
              <span class="opt-label">阈值</span>
              <el-button type="primary" :loading="debugging" @click="runDebug">执行检索</el-button>
            </div>
          </div>

          <div v-if="debugResult" class="mc-debug-result">
            <div class="mc-debug-summary">
              <span>模式 <strong>{{ debugResult.mode }}</strong></span>
              <span>耗时 <strong>{{ debugResult.latency_ms }} ms</strong></span>
              <span>Token <strong>{{ debugResult.token_used }} / {{ debugResult.token_budget }}</strong></span>
              <span>召回 <strong>{{ debugResult.items.filter((i) => i.injected).length }} / {{ debugResult.max_recall }}</strong></span>
              <span>向量 <strong>{{ debugResult.embedding_used ? '已命中' : '未使用' }}</strong></span>
            </div>
            <el-alert
              v-if="debugResult.embedding_error"
              type="warning"
              :closable="false"
              :title="`向量检索降级：${debugResult.embedding_error}`"
              show-icon
            />
            <el-table :data="debugResult.items" size="small" class="mc-table">
              <el-table-column prop="content" label="记忆内容" min-width="260" show-overflow-tooltip />
              <el-table-column label="类型" width="88">
                <template #default="{ row }">
                  <span class="type-tag" :class="row.memory_type">{{ typeLabel(row.memory_type) }}</span>
                </template>
              </el-table-column>
              <el-table-column prop="score" label="综合分" width="82" />
              <el-table-column prop="relevance" label="相关性" width="82" />
              <el-table-column prop="confidence" label="可信度" width="82" />
              <el-table-column prop="tokens" label="Token" width="72" />
              <el-table-column label="结果" width="120">
                <template #default="{ row }">
                  <span v-if="row.injected" class="debug-injected">已注入</span>
                  <span v-else class="debug-skipped">{{ skipLabel(row.skip_reason) }}</span>
                </template>
              </el-table-column>
            </el-table>
            <p v-if="!debugResult.items.length" class="mc-empty-inline">没有召回任何记忆，请检查记忆开关、阈值或作用域。</p>
          </div>

          <div class="mc-section-title">
            <span>最近检索记录</span>
            <button type="button" @click="loadLogs">刷新</button>
          </div>
          <el-table :data="logs" size="small" class="mc-table">
            <el-table-column prop="query" label="问题" min-width="220" show-overflow-tooltip />
            <el-table-column prop="injected_count" label="注入" width="70" />
            <el-table-column prop="token_used" label="Token" width="80" />
            <el-table-column prop="latency_ms" label="耗时(ms)" width="92" />
            <el-table-column label="时间" width="160">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="90">
              <template #default="{ row }">
                <el-button link type="primary" @click="inspectLog(row)">查看</el-button>
              </template>
            </el-table-column>
          </el-table>
          <p v-if="!logs.length" class="mc-empty-inline">暂无检索记录。</p>
        </div>
      </section>
    </div>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailVisible" title="记忆详情" size="460px">
      <div v-if="detail" class="mc-detail">
        <div class="mc-detail-head">
          <span class="type-tag" :class="detail.memory_type">{{ typeLabel(detail.memory_type) }}</span>
          <span class="status-tag" :class="detail.status">{{ statusLabel(detail.status) }}</span>
          <span class="scope-tag">{{ scopeLabel(detail.scope) }}</span>
        </div>
        <p class="mc-detail-content">{{ detail.content }}</p>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="重要性">{{ percent(detail.importance) }}</el-descriptions-item>
          <el-descriptions-item label="可信度">{{ percent(detail.confidence) }}</el-descriptions-item>
          <el-descriptions-item label="来源">{{ detail.source === 'manual' ? '手动添加' : '对话自动提取' }}</el-descriptions-item>
          <el-descriptions-item label="命中次数">{{ detail.hits }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="最近使用">{{ detail.last_used_at ? formatTime(detail.last_used_at) : '未使用' }}</el-descriptions-item>
          <el-descriptions-item label="有效期">{{ detail.valid_until ? formatTime(detail.valid_until) : '长期有效' }}</el-descriptions-item>
          <el-descriptions-item label="Embedding">{{ detail.embedding_model || '未生成' }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.review_note" label="审核备注">{{ detail.review_note }}</el-descriptions-item>
        </el-descriptions>
        <div class="mc-detail-actions">
          <el-button type="primary" @click="openEdit(detail)">编辑</el-button>
          <el-button @click="openVersions(detail)">版本历史</el-button>
        </div>
      </div>
    </el-drawer>

    <!-- 编辑对话框 -->
    <el-dialog v-model="editVisible" :title="editForm.id ? '编辑记忆' : '手动添加记忆'" width="560px">
      <el-form label-width="88px">
        <el-form-item label="内容">
          <el-input v-model="editForm.content" type="textarea" :rows="4" maxlength="500" show-word-limit />
        </el-form-item>
        <el-form-item label="记忆类型">
          <el-select v-model="editForm.memory_type" style="width: 100%">
            <el-option v-for="opt in typeOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="兼容分类">
          <el-select v-model="editForm.category" style="width: 100%">
            <el-option label="偏好 preference" value="preference" />
            <el-option label="事实 fact" value="fact" />
            <el-option label="指令 instruction" value="instruction" />
          </el-select>
        </el-form-item>
        <el-form-item label="作用域">
          <el-select v-model="editForm.scope" style="width: 100%">
            <el-option label="个人私有" value="user" />
            <el-option label="Agent 专属" value="agent" />
            <el-option label="团队共享" value="team" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="editForm.scope === 'agent'" label="Agent ID">
          <el-input v-model="editForm.agent_id" placeholder="绑定到的 Agent / Preset id，留空则不参与 Agent 检索" />
        </el-form-item>
        <el-form-item v-if="editForm.scope === 'team'" label="团队 ID">
          <el-input v-model="editForm.team_id" placeholder="团队运行上下文 id，例如 default" />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="editForm.status" style="width: 100%">
            <el-option label="生效" value="active" />
            <el-option label="待审核" value="pending" />
            <el-option label="已归档" value="archived" />
            <el-option label="已拒绝" value="rejected" />
          </el-select>
        </el-form-item>
        <el-form-item label="重要性">
          <el-slider v-model="editForm.importance" :min="0" :max="1" :step="0.05" show-input />
        </el-form-item>
        <el-form-item label="可信度">
          <el-slider v-model="editForm.confidence" :min="0" :max="1" :step="0.05" show-input />
        </el-form-item>
        <el-form-item label="有效期">
          <el-date-picker
            v-model="editForm.valid_until"
            type="datetime"
            placeholder="留空表示长期有效"
            value-format="YYYY-MM-DDTHH:mm:ss"
            style="width: 100%"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <!-- 版本历史 -->
    <el-dialog v-model="versionsVisible" title="版本历史" width="680px">
      <el-timeline v-if="versions.length" class="mc-timeline">
        <el-timeline-item
          v-for="ver in versions"
          :key="ver.id"
          :timestamp="formatTime(ver.created_at)"
          placement="top"
        >
          <div class="mc-version">
            <div class="mc-version-head">
              <strong>v{{ ver.version }}</strong>
              <span>{{ ver.change_type }}</span>
              <span>{{ ver.changed_by || 'system' }}</span>
            </div>
            <p>{{ String(ver.snapshot?.content || '') }}</p>
          </div>
        </el-timeline-item>
      </el-timeline>
      <el-empty v-else description="暂无版本记录" />
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowRight,
  Box,
  Clock,
  Coin,
  Collection,
  Connection,
  DataAnalysis,
  Files,
  MagicStick,
  Plus,
  Refresh,
  Search,
  Setting,
  Warning
} from '@element-plus/icons-vue'
import {
  archiveExpiredMemories,
  debugMemoryRetrieval,
  deleteMemoryItem,
  getMemoryOverview,
  getMemoryPolicy,
  getMemoryPreferences,
  listCenterItems,
  listMemoryVersions,
  listRetrievalLogs,
  mergeCenterItems,
  reviewCenterItem,
  updateCenterItem,
  type CenterItemQuery,
  type MemoryCenterItem,
  type MemoryOverview,
  type MemoryRetrievalDebug,
  type MemoryRetrievalLog,
  type MemoryScope,
  type MemoryStatus,
  type MemoryType,
  type MemoryVersion
} from '@/api/memory'

type TabKey = 'overview' | 'profile' | 'episodic' | 'semantic' | 'procedural' | 'review' | 'debug'

const tabs = [
  { key: 'overview' as TabKey, label: '记忆概览', icon: Collection, type: '' },
  { key: 'profile' as TabKey, label: '用户画像', icon: Files, type: 'user' },
  { key: 'episodic' as TabKey, label: '情景记忆', icon: Clock, type: 'episodic' },
  { key: 'semantic' as TabKey, label: '知识记忆', icon: DataAnalysis, type: 'semantic' },
  { key: 'procedural' as TabKey, label: '技能记忆', icon: MagicStick, type: 'procedural' },
  { key: 'review' as TabKey, label: '记忆审核', icon: Warning, type: '' },
  { key: 'debug' as TabKey, label: '检索调试', icon: Connection, type: '' }
]

const typeOptions = [
  { label: '用户画像 User', value: 'user' },
  { label: '情景记忆 Episodic', value: 'episodic' },
  { label: '知识记忆 Semantic', value: 'semantic' },
  { label: '技能记忆 Procedural', value: 'procedural' }
]

const activeTab = ref<TabKey>('overview')
const loading = ref(false)
const saving = ref(false)
const debugging = ref(false)
const overview = ref<MemoryOverview | null>(null)
const policyEnabled = ref(true)
const prefEnabled = ref(true)
const policyKnown = ref(false)
const prefKnown = ref(false)
const items = ref<MemoryCenterItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const selectedIds = ref<string[]>([])
const dateRange = ref<[string, string] | null>(null)
const filters = reactive<{ q: string; scope: '' | MemoryScope; status: '' | MemoryStatus }>({
  q: '',
  scope: '',
  status: ''
})

const detailVisible = ref(false)
const detail = ref<MemoryCenterItem | null>(null)
const editVisible = ref(false)
const versionsVisible = ref(false)
const versions = ref<MemoryVersion[]>([])
const editForm = reactive({
  id: '',
  content: '',
  memory_type: 'semantic' as MemoryType,
  category: 'fact' as 'preference' | 'fact' | 'instruction',
  scope: 'user' as MemoryScope,
  agent_id: '',
  team_id: '',
  status: 'active' as MemoryStatus,
  importance: 0.5,
  confidence: 0.8,
  valid_until: '' as string
})

const debugForm = reactive({
  q: '',
  mode: 'hybrid',
  max_recall: 12,
  token_budget: 800,
  threshold: 0.15
})
const debugResult = ref<MemoryRetrievalDebug | null>(null)
const logs = ref<MemoryRetrievalLog[]>([])

const isListTab = computed(() => ['profile', 'episodic', 'semantic', 'procedural'].includes(activeTab.value))
const currentTab = computed(() => tabs.find((tab) => tab.key === activeTab.value) || tabs[0])
const currentTabLabel = computed(() => currentTab.value.label)
const currentTabDesc = computed(() => {
  const map: Record<string, string> = {
    profile: '用户偏好、工作习惯、技术环境与长期要求。',
    episodic: '历史任务、排障过程、重要决策与执行结果。',
    semantic: '稳定事实、业务知识与技术信息；可多选合并相似记忆。',
    procedural: '经过验证的操作经验与可复用流程，不等同于正式 Agent Skill。'
  }
  return map[activeTab.value] || ''
})

const typeDistribution = computed(() => {
  const data = overview.value?.by_type || {}
  const max = Math.max(1, ...Object.values(data))
  const palette: Record<string, string> = {
    user: 'linear-gradient(90deg,#3b82f6,#60a5fa)',
    episodic: 'linear-gradient(90deg,#8b5cf6,#a78bfa)',
    semantic: 'linear-gradient(90deg,#06b6d4,#22d3ee)',
    procedural: 'linear-gradient(90deg,#f59e0b,#fbbf24)'
  }
  return typeOptions.map((opt) => ({
    key: opt.value,
    label: opt.label.split(' ')[0],
    count: data[opt.value] || 0,
    percent: Math.round(((data[opt.value] || 0) / max) * 100),
    color: palette[opt.value]
  }))
})

const activeCount = computed(() => overview.value?.by_status?.active ?? overview.value?.total ?? 0)
const pendingCount = computed(
  () => overview.value?.pending ?? overview.value?.by_status?.pending ?? 0
)
const archivedCount = computed(() => overview.value?.by_status?.archived ?? 0)
const conflictCount = computed(() => overview.value?.conflicts ?? 0)
const statusTotal = computed(
  () => activeCount.value + pendingCount.value + archivedCount.value
)

function statusPercent(value: number) {
  return statusTotal.value ? Math.round((value / statusTotal.value) * 100) : 0
}

const memoryStatus = computed(() => {
  if (!policyKnown.value && !prefKnown.value) return { text: '状态未知', tone: 'off' }
  if (!policyKnown.value) return { text: '平台状态未知', tone: 'off' }
  if (!policyEnabled.value) return { text: '平台已关闭', tone: 'off' }
  if (!prefKnown.value) return { text: '平台已启用', tone: 'on' }
  if (!prefEnabled.value) return { text: '个人已关闭', tone: 'warn' }
  return { text: '已启用', tone: 'on' }
})

function typeLabel(type?: string) {
  return typeOptions.find((opt) => opt.value === type)?.label.split(' ')[0] || '知识'
}
function statusLabel(status?: string) {
  const map: Record<string, string> = { active: '生效', pending: '待审核', archived: '已归档', rejected: '已拒绝' }
  return map[status || ''] || status || '-'
}
function scopeLabel(scope?: string) {
  const map: Record<string, string> = { user: '个人私有', agent: 'Agent 专属', team: '团队共享' }
  return map[scope || ''] || '个人私有'
}
function percent(value?: number) {
  return `${Math.round((value || 0) * 100)}%`
}
function skipLabel(reason: string) {
  const map: Record<string, string> = {
    below_threshold: '低于阈值',
    over_token_budget: '超出预算',
    over_max_recall: '超出上限',
    already_in_context: '对话已包含'
  }
  return map[reason] || reason || '未注入'
}
function formatTime(value?: string | null) {
  if (!value) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

async function loadOverview() {
  try {
    const res = await getMemoryOverview()
    overview.value = res.data
  } catch {
    ElMessage.error('加载记忆概览失败')
  }
}

async function loadMemoryStatus() {
  const [policy, pref] = await Promise.allSettled([getMemoryPolicy(), getMemoryPreferences()])
  if (policy.status === 'fulfilled') {
    policyEnabled.value = !!policy.value.data.enabled
    policyKnown.value = true
  }
  if (pref.status === 'fulfilled') {
    prefEnabled.value = !!pref.value.data.enabled
    prefKnown.value = true
  }
}

function openMemorySettings() {
  window.dispatchEvent(new CustomEvent('weftrix:open-settings', { detail: { key: 'memory' } }))
}

async function loadItems() {
  loading.value = true
  try {
    const query: CenterItemQuery = {
      page: page.value,
      page_size: pageSize.value
    }
    if (filters.q.trim()) query.q = filters.q.trim()
    if (filters.scope) query.scope = filters.scope
    if (filters.status) query.status = filters.status
    const type = tabs.find((tab) => tab.key === activeTab.value)?.type
    if (type) query.memory_type = type as MemoryType
    if (activeTab.value === 'review') query.status = 'pending'
    if (activeTab.value === 'episodic' && dateRange.value) {
      query.date_from = `${dateRange.value[0]}T00:00:00`
      query.date_to = `${dateRange.value[1]}T23:59:59`
    }
    const res = await listCenterItems(query)
    items.value = res.data.items
    total.value = res.data.total
  } catch {
    ElMessage.error('加载记忆列表失败')
  } finally {
    loading.value = false
  }
}

async function loadLogs() {
  try {
    const res = await listRetrievalLogs(15)
    logs.value = res.data
  } catch {
    logs.value = []
  }
}

function reloadItems() {
  page.value = 1
  selectedIds.value = []
  loadItems()
}

function switchTab(key: TabKey) {
  activeTab.value = key
  selectedIds.value = []
  if (key === 'overview') {
    loadOverview()
    return
  }
  if (key === 'debug') {
    loadLogs()
    return
  }
  filters.q = ''
  filters.scope = ''
  filters.status = ''
  dateRange.value = null
  page.value = 1
  loadItems()
}

function refreshAll() {
  loadOverview()
  loadMemoryStatus()
  if (isListTab.value || activeTab.value === 'review') loadItems()
  if (activeTab.value === 'debug') loadLogs()
}

function openDetail(item: MemoryCenterItem) {
  detail.value = item
  detailVisible.value = true
}

function openCreate() {
  Object.assign(editForm, {
    id: '',
    content: '',
    memory_type: (currentTab.value.type || 'semantic') as MemoryType,
    category: 'fact',
    scope: 'user',
    agent_id: '',
    team_id: '',
    status: 'active',
    importance: 0.7,
    confidence: 0.9,
    valid_until: ''
  })
  editVisible.value = true
}

function openEdit(item: MemoryCenterItem) {
  Object.assign(editForm, {
    id: item.id,
    content: item.content,
    memory_type: item.memory_type,
    category: item.category,
    scope: item.scope,
    agent_id: item.agent_id || '',
    team_id: item.team_id || '',
    status: item.status,
    importance: item.importance,
    confidence: item.confidence,
    valid_until: item.valid_until || ''
  })
  editVisible.value = true
}

async function saveEdit() {
  if (!editForm.content.trim()) {
    ElMessage.warning('记忆内容不能为空')
    return
  }
  saving.value = true
  try {
    if (editForm.id) {
      await updateCenterItem(editForm.id, {
        content: editForm.content,
        memory_type: editForm.memory_type,
        category: editForm.category,
        scope: editForm.scope,
        agent_id: editForm.agent_id || null,
        team_id: editForm.team_id || null,
        status: editForm.status,
        importance: editForm.importance,
        confidence: editForm.confidence,
        valid_until: editForm.valid_until || null
      })
      ElMessage.success('记忆已更新')
    } else {
      const { createMemoryItem } = await import('@/api/memory')
      await createMemoryItem(editForm.content, editForm.category, {
        memory_type: editForm.memory_type,
        scope: editForm.scope,
        agent_id: editForm.agent_id || null,
        team_id: editForm.team_id || null,
        importance: editForm.importance,
        confidence: editForm.confidence,
        explicit: true
      })
      ElMessage.success('记忆已添加')
    }
    editVisible.value = false
    refreshAll()
  } catch {
    ElMessage.error('保存失败')
  } finally {
    saving.value = false
  }
}

async function removeItem(item: MemoryCenterItem) {
  try {
    await ElMessageBox.confirm('删除后不可恢复，确认删除这条记忆？', '删除记忆', { type: 'warning' })
    await deleteMemoryItem(item.id)
    ElMessage.success('已删除')
    refreshAll()
  } catch {
    /* 用户取消 */
  }
}

async function review(item: MemoryCenterItem, action: 'approve' | 'reject') {
  try {
    await reviewCenterItem(item.id, action)
    ElMessage.success(action === 'approve' ? '已通过审核' : '已拒绝')
    refreshAll()
  } catch {
    ElMessage.error('审核操作失败')
  }
}

async function openVersions(item: MemoryCenterItem) {
  try {
    const res = await listMemoryVersions(item.id)
    versions.value = res.data
    versionsVisible.value = true
  } catch {
    ElMessage.error('加载版本历史失败')
  }
}

function toggleSelect(id: string) {
  const index = selectedIds.value.indexOf(id)
  if (index >= 0) selectedIds.value.splice(index, 1)
  else selectedIds.value.push(id)
}

async function mergeSelected() {
  try {
    await ElMessageBox.confirm(
      `将 ${selectedIds.value.length} 条相似记忆合并为一条，其余自动归档。是否继续？`,
      '合并记忆',
      { type: 'warning' }
    )
    await mergeCenterItems(selectedIds.value)
    ElMessage.success('记忆已合并')
    selectedIds.value = []
    refreshAll()
  } catch {
    /* 取消 */
  }
}

async function archiveExpired() {
  try {
    const res = await archiveExpiredMemories()
    ElMessage.success(`已归档 ${res.data.archived} 条过期记忆`)
    loadOverview()
  } catch {
    ElMessage.error('归档失败')
  }
}

async function runDebug() {
  if (!debugForm.q.trim()) {
    ElMessage.warning('请输入用于检索的问题')
    return
  }
  debugging.value = true
  try {
    const res = await debugMemoryRetrieval({
      q: debugForm.q.trim(),
      mode: debugForm.mode,
      max_recall: debugForm.max_recall,
      token_budget: debugForm.token_budget,
      threshold: debugForm.threshold
    })
    debugResult.value = res.data
    loadLogs()
  } catch {
    ElMessage.error('检索调试失败')
  } finally {
    debugging.value = false
  }
}

function inspectLog(log: MemoryRetrievalLog) {
  debugResult.value = {
    query: log.query,
    mode: 'history',
    embedding_used: false,
    embedding_error: '',
    latency_ms: log.latency_ms,
    token_budget: 0,
    token_used: log.token_used,
    max_recall: log.recall.length,
    threshold: 0,
    items: log.recall.map((row) => ({
      id: row.id,
      content: row.content,
      memory_type: (row.type || 'semantic') as MemoryType,
      category: 'fact',
      score: row.score || 0,
      relevance: 0,
      importance: 0,
      confidence: 0,
      recency: 0,
      usage: 0,
      tokens: row.tokens || 0,
      injected: true,
      skip_reason: ''
    })),
    skipped: log.skipped.map((row) => ({
      id: row.id,
      content: row.content,
      score: row.score || 0,
      reason: row.reason || ''
    })),
    log_id: log.id
  }
}

onMounted(() => {
  loadOverview()
  loadMemoryStatus()
})
</script>

<style scoped lang="scss">
.memory-center {
  display: flex;
  flex-direction: column;
  gap: 14px;
  width: 100%;
  min-height: 100%;
  padding: 18px 20px 24px;
  box-sizing: border-box;
}

/* ---------------- Hero ---------------- */
.mc-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 18px 20px;
  background:
    radial-gradient(100% 160% at 0% 0%, rgb(99 102 241 / 12%) 0%, transparent 55%),
    var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 14px;
}

.mc-hero-main {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}

.mc-mark {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  font-size: 22px;
  color: #fff;
  background: linear-gradient(135deg, #3b82f6 0%, #8b5cf6 100%);
  border-radius: 13px;
  box-shadow: 0 8px 20px -10px rgb(99 102 241 / 70%);
}

.mc-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.mc-title-row h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 650;
  color: var(--app-text-1);
}

.mc-hero-text p {
  max-width: 720px;
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.mc-chip {
  padding: 2px 9px;
  font-size: 11px;
  color: #4f46e5;
  background: rgb(99 102 241 / 10%);
  border-radius: 999px;

  &.warn {
    color: #b45309;
    background: rgb(245 158 11 / 12%);
  }
}

.mc-hero-actions {
  display: flex;
  flex: none;
  gap: 8px;
}

/* ---------------- Stats ---------------- */
.mc-stats {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
}

.mc-stat {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 13px 14px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 12px;

  strong {
    display: block;
    font-size: 19px;
    font-weight: 650;
    line-height: 1.15;
    color: var(--app-text-1);
    font-variant-numeric: tabular-nums;
  }

  small {
    display: block;
    margin-top: 2px;
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.mc-stat-icon {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  font-size: 16px;
  border-radius: 10px;

  &.blue { color: #2563eb; background: rgb(59 130 246 / 10%); }
  &.violet { color: #7c3aed; background: rgb(139 92 246 / 10%); }
  &.amber { color: #b45309; background: rgb(245 158 11 / 12%); }
  &.green { color: #047857; background: rgb(16 185 129 / 10%); }
  &.slate { color: #475569; background: rgb(100 116 139 / 10%); }
}

/* ---------------- Layout ---------------- */
.mc-layout {
  display: flex;
  align-items: stretch;
  gap: 14px;
  min-height: 0;
}

.mc-side {
  position: sticky;
  top: 12px;
  align-self: flex-start;
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 12px;
  width: 172px;
}

.mc-nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 12px;
}

.mc-nav-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  font-size: 12.5px;
  color: var(--app-text-2);
  text-align: left;
  background: transparent;
  border: 0;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.16s ease;

  &:hover {
    color: var(--app-primary);
    background: var(--app-surface-soft);
  }

  &.active {
    color: #fff;
    background: linear-gradient(135deg, #3b82f6 0%, #6366f1 100%);
    box-shadow: 0 4px 12px -6px rgb(79 70 229 / 55%);

    em {
      color: #fff;
      background: rgb(255 255 255 / 22%);
    }
  }

  em {
    margin-left: auto;
    padding: 0 6px;
    font-size: 10px;
    font-style: normal;
    color: #b45309;
    background: rgb(245 158 11 / 15%);
    border-radius: 999px;
  }
}

.mc-status {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 12px;
}

.mc-status-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.mc-status-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-2);
}

.mc-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 7px;
  font-size: 10.5px;
  font-weight: 500;
  white-space: nowrap;
  border-radius: 999px;

  i {
    width: 5px;
    height: 5px;
    background: currentcolor;
    border-radius: 50%;
  }

  &.on {
    color: #047857;
    background: rgb(16 185 129 / 12%);
  }

  &.warn {
    color: #b45309;
    background: rgb(245 158 11 / 14%);
  }

  &.off {
    color: var(--app-text-3);
    background: var(--app-surface-soft);
  }
}

/* 暗色下加深底色、改用亮色文字，保证对比度 */
:global(html.dark .mc-status-pill.on) {
  color: #34d399;
  background: rgb(16 185 129 / 20%);
}

:global(html.dark .mc-status-pill.warn) {
  color: #fbbf24;
  background: rgb(245 158 11 / 20%);
}

.mc-status-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;

  div {
    padding: 7px 4px;
    text-align: center;
    background: var(--app-surface-soft);
    border-radius: 8px;
  }

  strong {
    display: block;
    font-size: 15px;
    font-weight: 650;
    line-height: 1.2;
    color: var(--app-text-1);
    font-variant-numeric: tabular-nums;
  }

  small {
    display: block;
    margin-top: 2px;
    font-size: 10px;
    color: var(--app-text-3);
    white-space: nowrap;
  }
}

.mc-status-bar {
  display: flex;
  gap: 3px;
  height: 5px;
  overflow: hidden;
  background: var(--app-surface-soft);
  border-radius: 999px;

  i {
    flex: none;
    height: 100%;
    border-radius: 999px;
  }

  .ok {
    background: #10b981;
  }

  .warn {
    background: #f59e0b;
  }

  .muted {
    background: var(--app-border-strong);
  }
}

.mc-status-alert {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  margin: 0;
  padding: 7px 8px;
  font-size: 11px;
  line-height: 1.5;
  color: #b45309;
  background: rgb(245 158 11 / 10%);
  border-radius: 8px;

  button {
    padding: 0;
    font-size: 11px;
    color: var(--app-primary);
    cursor: pointer;
    background: transparent;
    border: 0;
  }
}

:global(html.dark .mc-status-alert) {
  color: #fbbf24;
  background: rgb(245 158 11 / 16%);
}

.mc-status-link {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 8px 9px;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  background: transparent;
  border: 1px solid var(--app-border);
  border-radius: 8px;
  transition: all 0.16s ease;

  span {
    flex: 1;
    text-align: left;
  }

  .arrow {
    font-size: 12px;
    color: var(--app-text-3);
  }

  &:hover {
    color: var(--app-primary);
    background: var(--app-surface-soft);
    border-color: var(--app-primary);
  }
}

.mc-content {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.mc-panel {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 320px;
  padding: 18px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 14px;
}

.mc-panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--app-border);

  h3 {
    margin: 0;
    font-size: 14.5px;
    font-weight: 650;
    color: var(--app-text-1);
  }

  p {
    margin: 5px 0 0;
    font-size: 12px;
    line-height: 1.55;
    color: var(--app-text-3);
  }
}

.mc-head-actions {
  display: flex;
  flex: none;
  gap: 8px;
}

/* ---------------- Overview ---------------- */
.mc-distribution {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px 2px;
}

.mc-dist-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}

.mc-dist-label {
  width: 70px;
  color: var(--app-text-2);
}

.mc-dist-bar {
  flex: 1;
  height: 6px;
  overflow: hidden;
  background: var(--app-surface-soft);
  border-radius: 999px;

  i {
    display: block;
    height: 100%;
    border-radius: 999px;
    transition: width 0.4s ease;
  }
}

.mc-dist-value {
  width: 30px;
  color: var(--app-text-3);
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.mc-section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 0 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-2);

  button {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    font-size: 11.5px;
    color: var(--app-primary);
    background: none;
    border: 0;
    cursor: pointer;
  }
}

.mc-latest {
  display: flex;
  flex-direction: column;
}

.mc-latest-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 4px;
  border-bottom: 1px solid var(--app-border);

  &:last-child { border-bottom: 0; }
}

.mc-latest-body {
  flex: 1;
  min-width: 0;

  p {
    margin: 0;
    overflow: hidden;
    font-size: 12.5px;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    display: block;
    margin-top: 3px;
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.type-dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #3b82f6;

  &.episodic { background: #8b5cf6; }
  &.semantic { background: #06b6d4; }
  &.procedural { background: #f59e0b; }
}

/* ---------------- Filters / list ---------------- */
.mc-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 14px 0;
}

.mc-search {
  width: 260px;
}

.mc-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.mc-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 11px;
  transition: border-color 0.16s ease, background 0.16s ease;

  &:hover {
    background: var(--app-surface);
    border-color: color-mix(in srgb, var(--app-primary) 28%, var(--app-border));
  }

  &.pending {
    background: rgb(245 158 11 / 4%);
    border-color: rgb(245 158 11 / 22%);
  }
}

.mc-item-main {
  flex: 1;
  min-width: 0;
}

.mc-item-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.type-tag,
.status-tag,
.scope-tag,
.conflict-tag {
  padding: 1px 7px;
  font-size: 10.5px;
  line-height: 18px;
  border-radius: 6px;
}

.type-tag {
  color: #2563eb;
  background: rgb(59 130 246 / 10%);

  &.episodic { color: #7c3aed; background: rgb(139 92 246 / 10%); }
  &.semantic { color: #0e7490; background: rgb(6 182 212 / 10%); }
  &.procedural { color: #b45309; background: rgb(245 158 11 / 12%); }
}

.status-tag {
  color: #047857;
  background: rgb(16 185 129 / 10%);

  &.pending { color: #b45309; background: rgb(245 158 11 / 14%); }
  &.archived { color: #475569; background: rgb(100 116 139 / 12%); }
  &.rejected { color: #b91c1c; background: rgb(239 68 68 / 10%); }
}

.scope-tag {
  color: var(--app-text-3);
  background: var(--app-surface);
  border: 1px solid var(--app-border);
}

.conflict-tag {
  color: #b91c1c;
  background: rgb(239 68 68 / 10%);
}

.mc-item-time {
  margin-left: auto;
  font-size: 11px;
  color: var(--app-text-3);
}

.mc-item-content {
  margin: 7px 0 0;
  font-size: 12.8px;
  line-height: 1.6;
  color: var(--app-text-1);
  word-break: break-word;
}

.mc-item-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 6px;
  font-size: 11px;
  color: var(--app-text-3);
}

.review-note {
  color: #b45309;
}

.mc-item-actions {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 2px;
  max-width: 210px;
}

.mc-pager {
  display: flex;
  justify-content: flex-end;
  padding-top: 14px;
}

/* ---------------- Debug ---------------- */
.mc-debug-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 0;
}

.mc-debug-options {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.opt-label {
  font-size: 11.5px;
  color: var(--app-text-3);
}

.mc-debug-result {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 11px;
}

.mc-debug-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  font-size: 11.5px;
  color: var(--app-text-3);

  strong {
    color: var(--app-text-1);
    font-weight: 600;
  }
}

.debug-injected {
  color: #047857;
  font-size: 11.5px;
}

.debug-skipped {
  color: #b45309;
  font-size: 11.5px;
}

.mc-empty-inline {
  padding: 10px 2px;
  margin: 0;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.mc-table {
  width: 100%;
}

/* ---------------- Detail / dialogs ---------------- */
.mc-detail {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.mc-detail-head {
  display: flex;
  gap: 6px;
}

.mc-detail-content {
  padding: 12px 14px;
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--app-text-1);
  background: var(--app-surface-soft);
  border-radius: 10px;
}

.mc-detail-actions {
  display: flex;
  gap: 8px;
}

.mc-timeline {
  max-height: 60vh;
  padding-left: 4px;
  overflow: auto;
}

.mc-version {
  padding: 10px 12px;
  background: var(--app-surface-soft);
  border-radius: 9px;

  p {
    margin: 6px 0 0;
    font-size: 12.5px;
    line-height: 1.6;
    color: var(--app-text-1);
  }
}

.mc-version-head {
  display: flex;
  gap: 10px;
  font-size: 11.5px;
  color: var(--app-text-3);

  strong {
    color: var(--app-primary);
  }
}

/* ---------------- Responsive ---------------- */
@media (max-width: 1280px) {
  .mc-stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

@media (max-width: 960px) {
  .mc-layout { flex-direction: column; }
  .mc-side {
    position: static;
    width: 100%;
  }
  .mc-nav {
    flex-direction: row;
    width: 100%;
    overflow-x: auto;
  }
  .mc-nav-item { width: auto; white-space: nowrap; }
  .mc-hero { flex-direction: column; align-items: flex-start; }
  .mc-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .mc-search { width: 100%; }
  .mc-item { flex-wrap: wrap; }
  .mc-item-actions { max-width: none; }
}
</style>
