<template>
  <aside class="app-sidebar" :class="{ collapsed: app.collapsed }">
    <div class="brand" @click="router.push('/chat')">
      <span class="brand-mark">
        <img src="/logo.png?v=3" alt="Weftrix" />
      </span>
      <span v-show="!app.collapsed" class="brand-text">
        <strong>Weftrix</strong>
        <small>智能体平台</small>
      </span>
    </div>

    <el-scrollbar class="nav-scroll">
      <nav class="nav">
        <div v-for="(group, groupIndex) in navGroups" :key="group.title" class="nav-group">
          <div v-show="!app.collapsed" class="nav-group-title">{{ group.title }}</div>

          <!-- 工作台标题下方的新会话主入口：始终可见，比行内「+」更醒目 -->
          <button
            v-if="groupIndex === 0 && !app.collapsed"
            type="button"
            class="new-session-btn"
            @click="newSession"
          >
            <el-icon :size="15"><Plus /></el-icon>
            <span>新会话</span>
          </button>

          <template v-for="item in group.items" :key="item.path">
            <el-tooltip :content="item.title" placement="right" :disabled="!app.collapsed">
              <div
                class="nav-item"
                :class="{ active: isItemActive(item) }"
                @click="onNavClick(item.path)"
              >
                <el-icon :size="17"><component :is="item.icon" /></el-icon>
                <span v-show="!app.collapsed" class="nav-label">{{ item.title }}</span>
                <span
                  v-if="item.path === '/history' && !app.collapsed"
                  class="nav-item-tools"
                >
                  <el-icon
                    class="nav-item-action session-toggle"
                    :class="{ open: sessionsOpen }"
                    :size="13"
                    :title="sessionsOpen ? '收起会话列表' : '展开会话列表'"
                    @click.stop="toggleSessions"
                  >
                    <ArrowDown />
                  </el-icon>
                  <el-icon
                    class="nav-item-action"
                    :size="13"
                    title="新建会话"
                    @click.stop="newSession"
                  >
                    <Plus />
                  </el-icon>
                </span>
                <span v-if="isActive(item.path)" class="nav-indicator" />
              </div>
            </el-tooltip>

            <!-- 通用子菜单：缩进展示，状态与父级联动 -->
            <div v-if="item.children && !app.collapsed" class="nav-sub">
              <div
                v-for="child in item.children"
                :key="child.path"
                class="nav-sub-item"
                :class="{ active: route.path === child.path }"
                @click="navigate(child.path)"
              >
                <span class="nav-sub-dot" />
                <span class="nav-sub-label">{{ child.title }}</span>
              </div>
            </div>

            <!-- 会话历史：可整体展开 / 收起，默认展示 10 条 -->
            <el-collapse-transition v-if="item.path === '/history' && !app.collapsed">
              <div v-show="sessionsOpen" class="session-sub">
                <div
                  v-for="s in visibleSessions"
                  :key="s.id"
                  class="session-sub-item"
                  :class="{ active: isCurrentSession(s.id) }"
                  :title="
                    runningSet.has(s.id)
                      ? `正在推理 · ${s.title || '未命名会话'}`
                      : s.title || '未命名会话'
                  "
                  @click="openSession(s.id)"
                >
                  <el-icon v-if="s.pinned" class="session-sub-pin" :size="10">
                    <Top />
                  </el-icon>
                  <span class="session-sub-name">{{ s.title || '未命名会话' }}</span>
                  <span v-if="runningSet.has(s.id)" class="session-sub-running" title="正在推理">
                    <i class="running-dot" />推理中
                  </span>
                  <span v-else class="session-sub-time">{{ fmtDate(s.created_at) }}</span>
                  <el-dropdown
                    trigger="click"
                    placement="bottom-end"
                    @command="(cmd: string) => onSessionCommand(cmd, s)"
                  >
                    <el-icon class="session-sub-menu-icon" :size="13" @click.stop>
                      <MoreFilled />
                    </el-icon>
                    <template #dropdown>
                      <el-dropdown-menu>
                        <el-dropdown-item command="pin">
                          <el-icon :size="13"><Top /></el-icon>
                          {{ s.pinned ? '取消置顶' : '置顶' }}
                        </el-dropdown-item>
                        <el-dropdown-item command="rename">
                          <el-icon :size="13"><EditPen /></el-icon>
                          重命名
                        </el-dropdown-item>
                        <el-dropdown-item command="archive">
                          <el-icon :size="13"><Box /></el-icon>
                          归档
                        </el-dropdown-item>
                        <el-dropdown-item command="delete" divided>
                          <el-icon :size="13"><Delete /></el-icon>
                          删除
                        </el-dropdown-item>
                      </el-dropdown-menu>
                    </template>
                  </el-dropdown>
                </div>

                <div v-if="!sessions.length" class="session-sub-empty">暂无会话</div>

                <div
                  v-if="sessions.length > RECENT_LIMIT"
                  class="session-sub-more"
                  @click="expanded = !expanded"
                >
                  {{ expanded ? '收起' : '查看更多' }}
                  <el-icon :size="10">
                    <ArrowUp v-if="expanded" />
                    <ArrowDown v-else />
                  </el-icon>
                </div>
              </div>
            </el-collapse-transition>
          </template>
        </div>
      </nav>
    </el-scrollbar>

    <div class="sidebar-footer">
      <el-tooltip content="设置" placement="right" :disabled="!app.collapsed">
        <div
          class="nav-item settings-entry"
          :class="{ active: settingsOpen }"
          @click="settingsOpen = true"
        >
          <el-icon :size="17"><component :is="settingsEntry.icon" /></el-icon>
          <span v-show="!app.collapsed" class="nav-label">{{ settingsEntry.title }}</span>
          <span v-if="settingsOpen" class="nav-indicator" />
        </div>
      </el-tooltip>
      <UsageStatsCard :collapsed="app.collapsed" />
      <span v-show="!app.collapsed" class="version" title="平台版本 v0.1.1">
        <span class="version-dot" />
        <span class="version-num">v0.1.1</span>
      </span>
    </div>

    <SettingsDialog ref="settingsRef" v-model="settingsOpen" />
  </aside>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import { ArrowDown, ArrowUp, Box, Delete, EditPen, MoreFilled, Plus, Top } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAppStore } from '@/store/app'
import { useChatStore } from '@/store/chat'
import { fetchMe } from '@/api/auth'
import type { ChatSession } from '@/types'
import { menuGroups, settingsEntry, type MenuItem } from '../menus'
import UsageStatsCard from './UsageStatsCard.vue'
import SettingsDialog from './SettingsDialog.vue'

const RECENT_LIMIT = 10

const route = useRoute()
const router = useRouter()
const app = useAppStore()
const chat = useChatStore()
const { sessions, runningSessionIds } = storeToRefs(chat)
const runningSet = computed(() => new Set(runningSessionIds.value))

const expanded = ref(false)
const settingsOpen = ref(false)
const settingsRef = ref<{ openSection?: (key: string) => void } | null>(null)

/** 其他页面通过事件唤起设置弹窗并定位到指定分区，复用现有设置入口 */
function openSettingsSection(event: Event) {
  const key = (event as CustomEvent<{ key?: string }>).detail?.key
  settingsOpen.value = true
  if (key) nextTick(() => settingsRef.value?.openSection?.(key))
}
// 系统审计为敏感入口：仅超级管理员或拥有 audit.read 的用户可见
const canAudit = ref(false)

// 历史会话列表整体展开 / 收起，状态持久化到本地
const SESSIONS_OPEN_KEY = 'aiops_sidebar_sessions_open'
const sessionsOpen = ref(localStorage.getItem(SESSIONS_OPEN_KEY) !== '0')

function toggleSessions() {
  sessionsOpen.value = !sessionsOpen.value
  localStorage.setItem(SESSIONS_OPEN_KEY, sessionsOpen.value ? '1' : '0')
}

/** 菜单点击：「会话历史」整行点击即展开 / 收起会话列表，其余菜单正常跳转 */
function onNavClick(path: string) {
  if (path === '/history') {
    toggleSessions()
    return
  }
  navigate(path)
}

/** 跳转菜单；点击当前已激活入口时通知页面重置，避免停留在上一次的结果页 */
function navigate(path: string) {
  if (route.path === path) {
    window.dispatchEvent(new CustomEvent('weftrix:route-reenter', { detail: { path } }))
    return
  }
  router.push(path)
}

// 子菜单默认常驻展开，父级入口点击后进入默认页
function isItemActive(item: MenuItem): boolean {
  if (item.children?.length) {
    return item.children.some((child) => isActive(child.path))
  }
  return isActive(item.path)
}

/** 按后端功能开关与权限过滤菜单 */
const navGroups = computed(() =>
  menuGroups.map((group) => ({
    ...group,
    items: group.items.filter((item) => {
      if (item.path === '/audit' && !canAudit.value) return false
      return true
    })
  }))
)
// 默认只看最近 10 条，点「查看更多」后展开全部
const visibleSessions = computed(() =>
  expanded.value ? sessions.value : sessions.value.slice(0, RECENT_LIMIT)
)

let runningTimer: number | undefined

onMounted(() => {
  window.addEventListener('weftrix:open-settings', openSettingsSection)
  // 审计入口权限（后端 /api/audit 本身也会做同样的权限校验）
  fetchMe()
    .then((res) => {
      canAudit.value = res.data.is_superuser || res.data.permissions.includes('audit.read')
    })
    .catch(() => {
      canAudit.value = false
    })
  chat.refresh().catch(() => {
    /* 会话列表加载失败不阻塞导航 */
  })
  chat.refreshRunning()
  // 轻量轮询运行态：后端只读内存，3 秒一次即可及时反映「推理中」
  runningTimer = window.setInterval(() => {
    if (!document.hidden) chat.refreshRunning()
  }, 3000)
})

onBeforeUnmount(() => {
  if (runningTimer) window.clearInterval(runningTimer)
  window.removeEventListener('weftrix:open-settings', openSettingsSection)
})

function isActive(path: string): boolean {
  return route.path === path || route.path.startsWith(`${path}/`)
}

function isCurrentSession(id: string): boolean {
  return route.path === '/chat' && chat.currentSessionId === id
}

function openSession(id: string) {
  router.push({ path: '/chat', query: { session: id } })
}

async function newSession() {
  const modelId = localStorage.getItem('chat.model_config_id') || null
  // 预设传 null：由后端绑定全局默认（标准模式），不复用上一次会话的预设
  const session = await chat.create('新会话', modelId, null)
  router.push({ path: '/chat', query: { session: session.id } })
}

/** 会话更多操作：置顶 / 重命名 / 归档 / 删除 */
async function onSessionCommand(command: string, session: ChatSession) {
  if (command === 'pin') {
    await chat.pin(session.id, !session.pinned)
    ElMessage.success(session.pinned ? '已取消置顶' : '已置顶')
    return
  }

  if (command === 'rename') {
    try {
      const { value } = await ElMessageBox.prompt('请输入新的会话名称', '重命名', {
        inputValue: session.title || '',
        inputValidator: (v: string) => (v && v.trim() ? true : '名称不能为空'),
        confirmButtonText: '确定',
        cancelButtonText: '取消'
      })
      await chat.rename(session.id, value.trim())
      ElMessage.success('已重命名')
    } catch {
      /* 用户取消 */
    }
    return
  }

  if (command === 'archive') {
    await chat.archive(session.id, true)
    ElMessage.success('已归档，可在「设置 → 会话归档管理」恢复')
    return
  }

  if (command === 'delete') {
    try {
      await ElMessageBox.confirm(`确定删除会话「${session.title || '未命名会话'}」？`, '删除会话', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消'
      })
    } catch {
      return
    }
    await chat.remove(session.id)
    ElMessage.success('已删除')
  }
}

function fmtDate(iso?: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
</script>

<style scoped lang="scss">
.app-sidebar {
  position: relative;
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  width: var(--app-sidebar-width);
  background: var(--app-sidebar-bg);
  border-right: 1px solid var(--app-border);
  transition: width 0.22s ease;

  &.collapsed {
    width: var(--app-sidebar-collapsed-width);
  }
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  height: var(--app-header-height);
  padding: 0 16px;
  overflow: hidden;
  cursor: pointer;
  border-bottom: 1px solid var(--app-border);

  .brand-mark {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    overflow: hidden;
    background: #08111b;
    border-radius: 9px;
    box-shadow: 0 4px 12px rgba(8, 17, 27, 0.22);
    flex-shrink: 0;

    img {
      display: block;
      width: 100%;
      height: 100%;
    }
  }

  .brand-text {
    display: flex;
    flex-direction: column;
    white-space: nowrap;
    line-height: 1.15;

    strong {
      font-size: 14px;
      font-weight: 700;
      color: var(--app-text-1);
      letter-spacing: 0.3px;
    }

    small {
      font-size: 11px;
      color: var(--app-text-3);
    }
  }
}

.nav-scroll {
  flex: 1;
  min-height: 0;
}

.nav {
  padding: 10px 10px 4px;
}

.nav-group + .nav-group {
  margin-top: 12px;
}

.nav-group-title {
  padding: 0 10px 6px;
  font-size: 11px;
  font-weight: 600;
  color: var(--app-text-3);
  letter-spacing: 0.6px;
}

// 工作台下的新会话主按钮：渐变主色 + 图标，作为侧边栏最醒目的操作入口
.new-session-btn {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
  width: calc(100% - 12px);
  height: 34px;
  margin: 2px 6px 8px;
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  color: #fff;
  letter-spacing: 0.3px;
  cursor: pointer;
  background: linear-gradient(135deg, #7c6cff 0%, #5b4cf0 100%);
  border: 0;
  border-radius: 9px;
  box-shadow: 0 6px 14px -8px rgb(91 76 240 / 70%);
  transition: transform 0.15s ease, box-shadow 0.15s ease, filter 0.15s ease;

  &:hover {
    filter: brightness(1.06);
    box-shadow: 0 8px 18px -8px rgb(91 76 240 / 80%);
    transform: translateY(-1px);
  }

  &:active {
    filter: brightness(0.98);
    transform: translateY(0);
  }
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 11px;
  margin-bottom: 2px;
  font-size: 13.5px;
  color: var(--app-text-2);
  cursor: pointer;
  border-radius: var(--app-radius-sm);
  transition: background-color 0.18s, color 0.18s;

  &:hover {
    color: var(--app-text-1);
    background: var(--app-surface-hover);

    .nav-item-action {
      opacity: 1;
    }
  }

  &.active {
    font-weight: 600;
    color: var(--app-primary);
    background: var(--app-primary-soft);
  }
}

.nav-label {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.nav-sub {
  position: relative;
  padding: 2px 0 6px 26px;
  margin-bottom: 4px;

  &::before {
    content: '';
    position: absolute;
    top: 4px;
    bottom: 10px;
    left: 22px;
    width: 1px;
    background: linear-gradient(180deg, var(--app-border) 0%, transparent 100%);
  }
}

.nav-sub-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px 7px 14px;
  margin-bottom: 1px;
  font-size: 12.5px;
  color: var(--app-text-2);
  cursor: pointer;
  border-radius: 7px;
  transition: background-color 0.16s, color 0.16s;

  &:hover {
    color: var(--app-text-1);
    background: var(--app-surface-hover);

    .nav-sub-dot {
      background: var(--app-primary);
    }
  }

  &.active {
    font-weight: 600;
    color: var(--app-primary);
    background: var(--app-primary-softer);

    .nav-sub-dot {
      background: var(--app-primary);
      box-shadow: 0 0 0 3px var(--app-primary-soft);
    }
  }
}

.nav-sub-dot {
  position: absolute;
  left: 3px;
  width: 5px;
  height: 5px;
  background: var(--app-border-strong);
  border-radius: 50%;
  transition: background-color 0.16s, box-shadow 0.16s;
}

.nav-sub-label {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.nav-item-action {
  flex-shrink: 0;
  margin-left: auto;
  padding: 2px;
  color: var(--app-text-3);
  cursor: pointer;
  // 常驻可见：不再只在悬停时出现，避免用户找不到「新建会话」入口
  opacity: 0.65;
  border-radius: 6px;
  transition: opacity 0.16s, color 0.16s, background-color 0.16s;

  &:hover {
    color: var(--app-primary);
    background: var(--app-primary-soft);
    opacity: 1;
  }
}

.nav-item-tools {
  display: flex;
  flex-shrink: 0;
  gap: 2px;
  align-items: center;
  margin-left: auto;

  .nav-item-action {
    margin-left: 0;
  }
}

// 会话列表展开 / 收起箭头：收起时朝右，展开时朝下
.session-toggle {
  transform: rotate(-90deg);
  transition:
    transform 0.24s cubic-bezier(0.34, 1.3, 0.5, 1),
    opacity 0.16s,
    color 0.16s,
    background-color 0.16s;

  &.open {
    transform: rotate(0deg);
  }
}

.nav-indicator {
  position: absolute;
  top: 50%;
  left: 0;
  width: 3px;
  height: 16px;
  background: var(--app-primary);
  border-radius: 0 2px 2px 0;
  transform: translateY(-50%);
}

.session-sub {
  position: relative;
  padding: 3px 0 6px 8px;
  margin-bottom: 4px;

  // 竖向导引线，区分菜单与会话列表
  &::before {
    content: '';
    position: absolute;
    top: 4px;
    bottom: 10px;
    left: 4px;
    width: 1px;
    background: linear-gradient(180deg, var(--app-border) 0%, transparent 100%);
  }
}

.session-sub-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 9px 6px 12px;
  margin-bottom: 1px;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  border-radius: 6px;
  transition: background-color 0.16s, color 0.16s;

  // 导引线上的节点圆点
  &::before {
    content: '';
    position: absolute;
    top: 50%;
    left: -6px;
    width: 4px;
    height: 4px;
    background: var(--app-border-strong);
    border-radius: 50%;
    transform: translate(-50%, -50%);
    transition: background-color 0.16s, box-shadow 0.16s;
  }

  &:hover {
    color: var(--app-text-1);
    background: var(--app-surface-hover);

    &::before {
      background: var(--app-primary);
    }
  }

  &.active {
    font-weight: 600;
    color: var(--app-primary);
    background: var(--app-primary-softer);

    &::before {
      background: var(--app-primary);
      box-shadow: 0 0 0 3px var(--app-primary-soft);
    }

    .session-sub-time {
      color: var(--app-primary);
      opacity: 0.7;
    }
  }
}

.session-sub-pin {
  flex-shrink: 0;
  color: var(--app-primary);
}

.session-sub-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.session-sub-time {
  flex-shrink: 0;
  font-size: 10px;
  color: var(--app-text-3);
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.2px;
  transition: color 0.16s;
}

/* 会话正在推理：替代时间显示，带呼吸点，切页也能看到哪个会话在跑 */
.session-sub-running {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  font-weight: 600;
  color: var(--app-primary);
  white-space: nowrap;
}

.running-dot {
  width: 6px;
  height: 6px;
  background: currentColor;
  border-radius: 50%;
  animation: running-pulse 1.1s ease-in-out infinite;
}

@keyframes running-pulse {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.8);
  }

  50% {
    opacity: 1;
    transform: scale(1.15);
  }
}

.session-sub-menu-icon {
  flex-shrink: 0;
  color: var(--app-text-3);
  cursor: pointer;
  opacity: 0.4;
  transition: opacity 0.16s, color 0.16s;

  &:hover {
    color: var(--app-primary);
    opacity: 1;
  }
}

.session-sub-item:hover .session-sub-menu-icon {
  opacity: 1;
}

.session-sub-empty {
  padding: 12px 8px 12px 12px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.session-sub-more {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  margin: 4px 2px 0 8px;
  padding: 5px 8px;
  font-size: 11.5px;
  color: var(--app-text-3);
  cursor: pointer;
  background: var(--app-surface-soft);
  border-radius: 6px;
  transition: color 0.16s, background-color 0.16s;

  &:hover {
    color: var(--app-primary);
    background: var(--app-primary-softer);
  }
}

.sidebar-footer {
  padding: 10px 10px 12px;
  border-top: 1px solid var(--app-border);

  .settings-entry {
    margin-bottom: 8px;
  }

  .version {
    display: flex;
    align-items: center;
    gap: 6px;
    box-sizing: border-box;
    width: 100%;
    margin: 10px 0 4px;
    padding: 5px 12px;
    font-size: 11px;
    font-weight: 600;
    color: #4c6ef5;
    letter-spacing: 0.4px;
    white-space: nowrap;
    cursor: default;
    user-select: none;
    background: linear-gradient(135deg, rgb(93 135 255 / 14%) 0%, rgb(124 92 255 / 10%) 100%);
    border: 1px solid rgb(93 135 255 / 20%);
    border-radius: 10px;
    box-shadow:
      0 1px 2px rgb(93 135 255 / 10%),
      inset 0 1px 0 rgb(255 255 255 / 60%);
    transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;

    &:hover {
      border-color: rgb(93 135 255 / 42%);
      box-shadow:
        0 4px 12px rgb(93 135 255 / 16%),
        inset 0 1px 0 rgb(255 255 255 / 70%);
      transform: translateY(-1px);
    }

    /* 状态圆点：绿色表示服务在线，外圈呼吸光晕 */
    .version-dot {
      position: relative;
      flex-shrink: 0;
      width: 6px;
      height: 6px;
      background: #22c55e;
      border-radius: 50%;
      box-shadow: 0 0 0 3px rgb(34 197 94 / 12%);

      &::after {
        content: '';
        position: absolute;
        inset: -3px;
        border: 1px solid rgb(34 197 94 / 35%);
        border-radius: 50%;
        animation: version-pulse 2.4s ease-out infinite;
      }
    }

    .version-num {
      font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
      font-size: 11px;
      font-variant-numeric: tabular-nums;
      letter-spacing: 0.3px;
    }
  }
}

@keyframes version-pulse {
  0% {
    transform: scale(0.85);
    opacity: 0.7;
  }
  70% {
    transform: scale(1.6);
    opacity: 0;
  }
  100% {
    transform: scale(1.6);
    opacity: 0;
  }
}
</style>
