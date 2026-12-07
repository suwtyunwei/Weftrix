<template>
  <el-dialog
    v-model="visible"
    class="settings-dialog"
    width="min(1680px, 98vw)"
    top="4vh"
    :show-close="false"
    append-to-body
    destroy-on-close
  >
    <template #header>
      <div class="sd-header">
        <div class="sd-title">
          <span class="sd-title-mark">
            <el-icon :size="18"><Setting /></el-icon>
          </span>
          <div class="sd-title-text">
            <strong>设置</strong>
            <small>平台与能力配置</small>
          </div>
        </div>
        <button type="button" class="sd-close" aria-label="关闭" @click="visible = false">
          <el-icon :size="16"><Close /></el-icon>
        </button>
      </div>
    </template>

    <div class="sd-body">
      <aside class="sd-nav">
        <el-scrollbar class="sd-nav-scroll">
          <div v-for="group in visibleGroups" :key="group.title" class="sd-nav-group">
            <div class="sd-nav-group-title">{{ group.title }}</div>
            <div
              v-for="item in group.items"
              :key="item.key"
              class="sd-nav-item"
              :class="{ active: item.key === activeKey }"
              @click="activeKey = item.key"
            >
              <el-icon :size="15"><component :is="item.icon" /></el-icon>
              <span class="sd-nav-label">{{ item.title }}</span>
              <span v-if="item.key === activeKey" class="sd-nav-indicator" />
            </div>
          </div>
        </el-scrollbar>
      </aside>

      <section class="sd-content">
        <transition name="fade-slide" mode="out-in">
          <component :is="activeView" :key="activeKey" />
        </transition>
      </section>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch, type Component } from 'vue'
import { Close, Setting } from '@element-plus/icons-vue'
import { settingsGroups } from '../menus'
import { fetchMe } from '@/api/auth'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [boolean] }>()

const STORAGE_KEY = 'settings.active_key'

const views: Record<string, Component> = {
  suggest: defineAsyncComponent(() => import('@/views/settings/SuggestSettingsView.vue')),
  mcp: defineAsyncComponent(() => import('@/views/mcp/McpView.vue')),
  'mcp-server': defineAsyncComponent(() => import('@/views/mcp/McpServerView.vue')),
  plugins: defineAsyncComponent(() => import('@/views/plugins/PluginsView.vue')),
  'knowledge-base': defineAsyncComponent(() => import('@/views/settings/KnowledgeBaseView.vue')),
  'agent-teams': defineAsyncComponent(() => import('@/views/settings/AgentTeamsView.vue')),
  models: defineAsyncComponent(() => import('@/views/models/ModelsView.vue')),
  presets: defineAsyncComponent(() => import('@/views/presets/PresetsView.vue')),
  skills: defineAsyncComponent(() => import('@/views/skills/SkillsView.vue')),
  'dsh-upgrade': defineAsyncComponent(() => import('@/views/settings/DshUpgradeView.vue')),
  runtime: defineAsyncComponent(() => import('@/views/settings/RuntimeView.vue')),
  'sessions-archive': defineAsyncComponent(() => import('@/views/sessions/ArchiveView.vue')),
  memory: defineAsyncComponent(() => import('@/views/settings/MemoryView.vue')),
  openapi: defineAsyncComponent(() => import('@/views/openapi/OpenApiView.vue')),
  ldap: defineAsyncComponent(() => import('@/views/settings/LdapView.vue')),
  oidc: defineAsyncComponent(() => import('@/views/settings/OidcView.vue')),
  sms: defineAsyncComponent(() => import('@/views/settings/SmsView.vue')),
  rbac: defineAsyncComponent(() => import('@/views/settings/RbacView.vue'))
}

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

// 当前用户的权限：超级管理员（*）可见全部设置项
const loaded = ref(false)
const isSuper = ref(false)
const permissions = ref<Set<string>>(new Set())

onMounted(async () => {
  try {
    const res = await fetchMe()
    isSuper.value = res.data.is_superuser
    permissions.value = new Set(res.data.permissions || [])
  } catch {
    /* 读取失败时按登录用户默认可见 */
  } finally {
    loaded.value = true
  }
})

const visibleGroups = computed(() =>
  settingsGroups
    .map((group) => ({
      ...group,
      items: group.items.filter(
        (item) =>
          !loaded.value ||
          !item.permission ||
          isSuper.value ||
          permissions.value.has(item.permission)
      )
    }))
    .filter((group) => group.items.length > 0)
)

const firstKey = computed(() => visibleGroups.value[0]?.items[0]?.key ?? 'openapi')
const storedKey = localStorage.getItem(STORAGE_KEY) ?? ''
const activeKey = ref(storedKey in views ? storedKey : (settingsGroups[0]?.items[0]?.key ?? 'openapi'))
const activeView = computed(() => views[activeKey.value] ?? views[firstKey.value])

/** 供外部快捷入口直接定位到指定设置分区 */
function openSection(key: string) {
  if (key in views) activeKey.value = key
}
defineExpose({ openSection })

watch(activeKey, (key) => localStorage.setItem(STORAGE_KEY, key))
watch(visibleGroups, (groups) => {
  const keys = groups.flatMap((group) => group.items.map((item) => item.key))
  if (loaded.value && !keys.includes(activeKey.value)) {
    activeKey.value = firstKey.value
  }
})
</script>

<style lang="scss">
/* 对话框本体由 Element Plus 渲染并挂载到 body，需用非 scoped 样式 */
.settings-dialog {
  padding: 0;
  overflow: hidden;
  border-radius: 18px;
  box-shadow: 0 24px 64px rgba(15, 23, 42, 0.22);
}

.settings-dialog .el-dialog__header {
  padding: 0;
  margin: 0;
}

.settings-dialog .el-dialog__body {
  padding: 0;
}
</style>

<style scoped lang="scss">
.sd-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 20px;
  background: var(--app-surface);
  border-bottom: 1px solid var(--app-border);
}

.sd-title {
  display: flex;
  align-items: center;
  gap: 12px;
}

.sd-title-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  color: #fff;
  background: linear-gradient(135deg, var(--app-primary) 0%, #7c5cfc 100%);
  border-radius: 10px;
  box-shadow: 0 6px 16px var(--app-primary-shadow);
}

.sd-title-text {
  display: flex;
  flex-direction: column;
  gap: 1px;

  strong {
    font-size: 15px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  small {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.sd-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  color: var(--app-text-3);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 8px;
  transition: background-color 0.16s, color 0.16s;

  &:hover {
    color: var(--app-text-1);
    background: var(--app-surface-hover);
  }
}

.sd-body {
  display: flex;
  height: min(84vh, 900px);
  min-height: 520px;
  background: var(--app-bg);
}

.sd-nav {
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  width: 208px;
  background: var(--app-surface);
  border-right: 1px solid var(--app-border);
}

.sd-nav-scroll {
  flex: 1;
  min-height: 0;
  padding: 12px 10px;
}

.sd-nav-group + .sd-nav-group {
  margin-top: 12px;
}

.sd-nav-group-title {
  padding: 0 10px 6px;
  font-size: 11px;
  font-weight: 600;
  color: var(--app-text-3);
  letter-spacing: 0.5px;
}

.sd-nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 11px;
  margin-bottom: 2px;
  font-size: 13px;
  color: var(--app-text-2);
  cursor: pointer;
  border-radius: var(--app-radius-sm);
  transition: background-color 0.18s, color 0.18s;

  &:hover {
    color: var(--app-text-1);
    background: var(--app-surface-hover);
  }

  &.active {
    font-weight: 600;
    color: var(--app-primary);
    background: var(--app-primary-soft);
  }
}

.sd-nav-label {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.sd-nav-indicator {
  position: absolute;
  top: 50%;
  left: 0;
  width: 3px;
  height: 15px;
  background: var(--app-primary);
  border-radius: 0 2px 2px 0;
  transform: translateY(-50%);
}

.sd-content {
  flex: 1;
  min-width: 0;
  overflow: auto;
}

/* 统一右侧内容区规范：所有设置子页面撑满容器，禁止页面自身居中收窄 */
.sd-content > :deep(*) {
  box-sizing: border-box;
  width: 100%;
  min-height: 100%;
}
</style>
