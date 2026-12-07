<template>
  <div class="dsh-upgrade-view">
    <header class="du-head">
      <div class="head-text">
        <h3>DSH 升级</h3>
        <p>
          平台底层基于 dsh 运行。这里统一检查 dsh CLI 与 Python SDK 的官方最新版本，
          一键完成升级；升级后新版本能力经适配层自动生效。
        </p>
      </div>
      <div class="head-actions">
        <el-button :icon="Refresh" :loading="checking" :disabled="running" @click="check(true)">
          检查更新
        </el-button>
        <el-button
          :icon="RefreshLeft"
          :loading="starting || running"
          :disabled="!rollbackAvailable"
          @click="rollback"
        >
          一键回滚
        </el-button>
        <el-button
          type="primary"
          :icon="Upload"
          :loading="starting || running"
          @click="startUpgrade"
        >
          一键升级
        </el-button>
      </div>
    </header>

    <el-alert
      v-if="status?.error"
      type="error"
      :closable="false"
      show-icon
      :title="status.error"
      class="du-alert"
    />

    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon"><el-icon><Upload /></el-icon></span>
          <div class="panel-text">
            <strong>版本</strong>
            <small>{{ checkedText }}</small>
          </div>
        </div>
        <el-tag v-if="hasUpdate" type="warning" size="small" effect="plain" round>有可用更新</el-tag>
        <el-tag v-else-if="status?.checked_at" type="success" size="small" effect="plain" round>
          已是最新
        </el-tag>
      </div>

      <div class="version-grid">
        <div v-for="item in status?.components || []" :key="item.key" class="version-card">
          <div class="vc-head">
            <strong>{{ item.title }}</strong>
            <el-tag v-if="item.has_update" type="warning" size="small" effect="plain">可升级</el-tag>
            <el-tag v-else-if="item.current && item.latest" type="success" size="small" effect="plain">
              最新
            </el-tag>
          </div>
          <div class="vc-versions">
            <span class="vc-version">{{ item.current || '未安装' }}</span>
            <el-icon class="vc-arrow"><Right /></el-icon>
            <span class="vc-version latest">{{ item.latest || '未检查' }}</span>
          </div>
          <code class="vc-command">{{ item.command }}</code>
          <span v-if="item.error" class="vc-error">检查失败：{{ item.error }}</span>
        </div>
      </div>

      <div class="rollback-row" :class="{ ready: rollbackAvailable }">
        <el-icon><RefreshLeft /></el-icon>
        <span v-if="rollbackAvailable">回滚点：{{ rollbackText }}</span>
        <span v-else>暂无回滚点：执行一次一键升级后会自动记录升级前的版本，可用于一键回滚</span>
      </div>

      <div class="compat-block">
        <div class="compat-head">
          <strong>插件兼容性</strong>
          <span class="du-hint">
            {{ compatTarget ? `目标 dsh CLI ${compatTarget}` : '检查更新后校验' }}
          </span>
        </div>
        <template v-if="compatPlugins.length">
          <div class="compat-list">
            <span
              v-for="plugin in compatPlugins"
              :key="plugin.profile + ':' + plugin.name"
              class="compat-chip"
              :class="plugin.status"
              :title="plugin.required ? `要求 ${plugin.required}` : '未声明 dsh 版本约束'"
            >
              {{ plugin.name }}
              <em v-if="plugin.required">{{ plugin.required }}</em>
            </span>
          </div>
          <p v-if="incompatiblePlugins.length" class="compat-warn">
            不兼容插件：{{ incompatiblePlugins.map((item) => item.name).join('、') }}；
            升级或回滚前请先升级/卸载这些插件，或在确认风险后强制执行。
          </p>
        </template>
        <p v-else class="du-hint">
          {{
            status?.compatibility?.target
              ? '当前未安装市场插件，无需校验兼容性'
              : '点击「检查更新」后展示插件兼容性'
          }}
        </p>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon"><el-icon><InfoFilled /></el-icon></span>
          <div class="panel-text">
            <strong>运行时能力</strong>
            <small>由适配层按组件真实探测，升级后自动刷新</small>
          </div>
        </div>
        <span class="du-hint">
          模式 {{ status?.capabilities.runtime_mode || '-' }} · profile
          {{ status?.capabilities.profile || '-' }}
        </span>
      </div>

      <div class="component-row">
        <span
          v-for="(item, key) in status?.capabilities.components || {}"
          :key="key"
          class="component-chip"
          :class="item.available ? 'on' : 'off'"
        >
          <i class="dot" />
          {{ item.title }} {{ item.available ? '已安装' : '未安装' }}
        </span>
      </div>

      <div class="cap-grid">
        <div
          v-for="feature in status?.capabilities.features || []"
          :key="feature.key"
          class="cap-item"
          :class="feature.available ? 'on' : 'off'"
        >
          <div class="cap-text">
            <strong>{{ feature.title }}</strong>
            <small>{{ feature.description }}</small>
          </div>
          <span class="cap-state">{{ feature.available ? '可用' : '不可用' }}</span>
        </div>
      </div>
    </section>

    <section v-if="logLines.length || running || status?.ok != null" class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon"><el-icon><Document /></el-icon></span>
          <div class="panel-text">
            <strong>升级日志</strong>
            <small>{{ stageText }}</small>
          </div>
        </div>
        <el-tag
          :type="running ? 'warning' : status?.ok ? 'success' : 'danger'"
          size="small"
          effect="plain"
          round
        >
          {{ running ? '升级中' : status?.ok ? '已完成' : '失败' }}
        </el-tag>
      </div>

      <el-progress
        v-if="running"
        :percentage="100"
        :indeterminate="true"
        :duration="2"
        :show-text="false"
        class="du-progress"
      />
      <pre ref="logBox" class="upgrade-log">{{ logText }}</pre>

      <p v-if="!running && status?.ok" class="du-note">
        <el-icon><InfoFilled /></el-icon>
        <span>
          {{
            status?.restarted_web
              ? 'DSH Web GUI 已按原端口重启。'
              : 'CLI 升级完成，DSH Web GUI 未运行无需重启。'
          }}
          Python SDK 变更需重启后端进程后生效。
        </span>
      </p>
    </section>

    <p class="du-foot">
      <el-icon><InfoFilled /></el-icon>
      升级过程会执行 npm / pip 命令；CLI 升级前若 DSH Web GUI 正在运行会自动停止，完成后自动拉起。
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Document, InfoFilled, Refresh, RefreshLeft, Right, Upload } from '@element-plus/icons-vue'
import {
  checkDshUpgrade,
  fetchDshUpgradeLog,
  fetchDshUpgradeStatus,
  rollbackDshUpgrade,
  startDshUpgrade
} from '@/api/dshUpgrade'
import type { DshUpgradeStatus } from '@/types'

const status = ref<DshUpgradeStatus | null>(null)
const checking = ref(false)
const starting = ref(false)
const logLines = ref<string[]>([])
const logOffset = ref(0)
const logBox = ref<HTMLElement | null>(null)
let timer: number | undefined

const running = computed(() => Boolean(status.value?.running))
const hasUpdate = computed(() => (status.value?.components || []).some((item) => item.has_update))
const rollbackAvailable = computed(() => Boolean(status.value?.rollback?.available))
const rollbackText = computed(() => {
  const point = status.value?.rollback
  if (!point?.available) return ''
  const versions = point.components.map((item) => `${item.title} ${item.target}`).join('、')
  const at = point.created_at ? new Date(point.created_at * 1000).toLocaleString() : ''
  return at ? `${versions}（${at} 记录）` : versions
})
const compatTarget = computed(() => status.value?.compatibility?.target || '')
const compatPlugins = computed(() => status.value?.compatibility?.plugins || [])
const incompatiblePlugins = computed(() =>
  compatPlugins.value.filter((item) => item.status === 'incompatible')
)
const logText = computed(() => (logLines.value.length ? logLines.value.join('\n') : '等待日志…'))
const stageText = computed(() => {
  if (running.value) return status.value?.stage || '执行中…'
  if (status.value?.ok === false) return status.value?.error || '升级失败'
  if (status.value?.ok) return '升级完成'
  return '尚未执行升级'
})
const checkedText = computed(() => {
  const at = status.value?.checked_at
  if (!at) return '尚未检查最新版本'
  return `最新版本检查于 ${new Date(at * 1000).toLocaleString()}`
})

function applyStatus(next: DshUpgradeStatus) {
  const wasRunning = Boolean(status.value?.running)
  status.value = next
  if (next.running) {
    startPolling()
  } else {
    stopPolling()
    starting.value = false
    const verb = next.action === 'rollback' ? '回滚' : '升级'
    if (wasRunning && next.ok === true) ElMessage.success(`dsh ${verb}完成`)
    if (wasRunning && next.ok === false) ElMessage.error(next.error || `dsh ${verb}失败`)
  }
}

async function loadStatus() {
  try {
    const res = await fetchDshUpgradeStatus()
    applyStatus(res.data)
  } catch {
    /* 请求异常由 axios 拦截器统一提示 */
  }
}

async function check(force: boolean) {
  checking.value = true
  try {
    const res = force ? await checkDshUpgrade() : await fetchDshUpgradeStatus()
    applyStatus(res.data)
  } catch {
    /* 请求异常由 axios 拦截器统一提示 */
  } finally {
    checking.value = false
  }
}

async function pullLog() {
  try {
    const res = await fetchDshUpgradeLog(logOffset.value)
    if (res.data.lines.length) {
      logLines.value.push(...res.data.lines)
      logOffset.value = res.data.offset
      scrollLog()
    }
  } catch {
    /* 轮询日志失败不打断升级状态刷新 */
  }
}

function scrollLog() {
  nextTick(() => {
    if (logBox.value) logBox.value.scrollTop = logBox.value.scrollHeight
  })
}

async function startUpgrade() {
  const targets = status.value?.components || []
  const lines = targets.map((item) => `${item.title}：${item.command}`).join('\n')
  const risky = incompatiblePlugins.value
  const risk = risky.length
    ? `\n\n以下插件与目标 dsh CLI ${compatTarget.value} 不兼容：\n` +
      risky.map((item) => `${item.name}（要求 ${item.required}）`).join('\n') +
      '\n继续升级可能导致这些插件失效。\n'
    : ''
  try {
    await ElMessageBox.confirm(
      `将执行以下升级命令：\n\n${lines}${risk}\n升级期间对应运行时不可用，完成后需重启后端进程加载新 SDK。`,
      risky.length ? '确认强制升级' : '确认一键升级',
      {
        type: 'warning',
        confirmButtonText: risky.length ? '仍然升级' : '开始升级',
        cancelButtonText: '取消'
      }
    )
  } catch {
    return
  }

  starting.value = true
  logLines.value = []
  logOffset.value = 0
  try {
    const res = await startDshUpgrade(undefined, risky.length > 0)
    applyStatus(res.data)
    await pullLog()
    startPolling()
  } catch {
    starting.value = false
  }
}

async function rollback() {
  const point = status.value?.rollback
  if (!point?.available) return
  const lines = point.components
    .map((item) => `${item.title}：${item.current || '未知'} → ${item.target}`)
    .join('\n')
  const risky = (status.value?.rollback_compatibility?.plugins || []).filter(
    (item) => item.status === 'incompatible'
  )
  const risk = risky.length
    ? `\n\n以下插件与回滚目标 dsh CLI 不兼容：\n` +
      risky.map((item) => `${item.name}（要求 ${item.required}）`).join('\n') +
      '\n继续回滚可能导致这些插件失效。\n'
    : ''
  try {
    await ElMessageBox.confirm(
      `将回滚到升级前的版本：\n\n${lines}${risk}\n回滚成功后回滚点会被清除，后端仍需重启以加载旧版 SDK。`,
      risky.length ? '确认强制回滚' : '确认一键回滚',
      {
        type: 'warning',
        confirmButtonText: risky.length ? '仍然回滚' : '开始回滚',
        cancelButtonText: '取消'
      }
    )
  } catch {
    return
  }

  starting.value = true
  logLines.value = []
  logOffset.value = 0
  try {
    const res = await rollbackDshUpgrade(undefined, risky.length > 0)
    applyStatus(res.data)
    await pullLog()
    startPolling()
  } catch {
    starting.value = false
  }
}

async function poll() {
  await loadStatus()
  await pullLog()
}

function startPolling() {
  if (timer) return
  timer = window.setInterval(poll, 1500)
}

function stopPolling() {
  if (!timer) return
  window.clearInterval(timer)
  timer = undefined
}

onMounted(async () => {
  await loadStatus()
  await pullLog()
  if (running.value) startPolling()
  await check(true)
})

onUnmounted(stopPolling)
</script>

<style scoped lang="scss">
.dsh-upgrade-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.du-head {
  display: flex;
  gap: 16px;
  align-items: flex-start;
  justify-content: space-between;

  h3 {
    margin: 0 0 4px;
    font-size: 17px;
    color: var(--app-text-1);
  }

  p {
    max-width: 760px;
    margin: 0;
    font-size: 12.5px;
    line-height: 1.65;
    color: var(--app-text-3);
  }
}

.head-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;

  :deep(.el-button + .el-button) {
    margin-left: 0;
  }
}

.du-alert {
  margin: 0;
}

.panel {
  padding: 14px 16px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-md, 12px);
}

.panel-head {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 12px;
}

.panel-title {
  display: flex;
  flex: 1;
  gap: 10px;
  align-items: center;
  min-width: 0;
}

.panel-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: var(--app-primary);
  background: var(--app-primary-soft, rgb(64 158 255 / 12%));
  border-radius: 9px;
}

.panel-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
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

.version-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 12px;
}

.version-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  background: var(--app-surface-hover);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm, 8px);
}

.vc-head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;

  strong {
    font-size: 13px;
    color: var(--app-text-1);
  }
}

.vc-versions {
  display: flex;
  gap: 10px;
  align-items: center;
}

.vc-version {
  font-family: var(--app-font-mono, ui-monospace, SFMono-Regular, Menlo, monospace);
  font-size: 13px;
  color: var(--app-text-2);

  &.latest {
    color: var(--app-primary);
  }
}

.vc-arrow {
  color: var(--app-text-3);
}

.vc-command {
  display: block;
  padding: 6px 8px;
  overflow: hidden;
  font-size: 11px;
  color: var(--app-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
  background: var(--app-surface);
  border: 1px dashed var(--app-border);
  border-radius: 6px;
}

.vc-error {
  font-size: 11.5px;
  color: var(--el-color-danger);
}

.rollback-row {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-top: 10px;
  padding: 8px 10px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--app-text-3);
  background: var(--app-surface-hover);
  border: 1px dashed var(--app-border);
  border-radius: var(--app-radius-sm, 8px);

  &.ready {
    color: var(--el-color-warning-dark-2, #b88230);
    border-color: rgb(230 162 60 / 45%);
  }
}

.compat-block {
  margin-top: 10px;
  padding: 10px 12px;
  background: var(--app-surface-hover);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm, 8px);
}

.compat-head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;

  strong {
    font-size: 12.5px;
    color: var(--app-text-1);
  }
}

.compat-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.compat-chip {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 2px 8px;
  font-size: 11px;
  color: var(--app-text-2);
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 999px;

  em {
    font-style: normal;
    opacity: 0.7;
  }

  &.compatible {
    color: #15803d;
    border-color: rgb(34 197 94 / 40%);
  }

  &.incompatible {
    color: #b91c1c;
    border-color: rgb(239 68 68 / 45%);
  }

  &.unknown,
  &.undeclared {
    color: var(--app-text-3);
  }
}

.compat-warn {
  margin: 8px 0 0;
  font-size: 11.5px;
  line-height: 1.55;
  color: #b91c1c;
}

.du-hint {
  flex-shrink: 0;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.component-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.component-chip {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 3px 10px;
  font-size: 11.5px;
  color: var(--app-text-2);
  background: var(--app-surface-hover);
  border: 1px solid var(--app-border);
  border-radius: 999px;

  .dot {
    width: 6px;
    height: 6px;
    background: var(--app-text-3);
    border-radius: 50%;
  }

  &.on .dot {
    background: #22c55e;
  }

  &.off .dot {
    background: #ef4444;
  }
}

.cap-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 10px;
}

.cap-item {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm, 8px);

  &.on {
    background: rgb(34 197 94 / 6%);
  }

  &.off {
    background: rgb(148 163 184 / 6%);
  }
}

.cap-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 1px;
  min-width: 0;

  strong {
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.cap-state {
  flex-shrink: 0;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.du-progress {
  margin-bottom: 10px;
}

.upgrade-log {
  max-height: 260px;
  padding: 10px 12px;
  margin: 0;
  overflow: auto;
  font-family: var(--app-font-mono, ui-monospace, SFMono-Regular, Menlo, monospace);
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--app-text-2);
  white-space: pre-wrap;
  word-break: break-all;
  background: var(--app-surface-hover);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm, 8px);
}

.du-note,
.du-foot {
  display: flex;
  gap: 6px;
  align-items: flex-start;
  margin: 10px 0 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.du-foot {
  margin: 0;
  padding-left: 2px;
}
</style>
