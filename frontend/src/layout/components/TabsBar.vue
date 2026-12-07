<template>
  <div v-if="app.tabs.length" class="tabs-bar">
    <el-scrollbar>
      <div class="tabs-inner">
        <div
          v-for="tab in app.tabs"
          :key="tab.path"
          class="tab"
          :class="{ active: tab.path === route.path }"
          @click="activate(tab.path)"
        >
          <span class="tab-dot" />
          <span class="tab-title">{{ tab.title }}</span>
          <el-icon
            v-if="app.tabs.length > 1"
            class="tab-close"
            :size="11"
            @click.stop="close(tab.path)"
          >
            <Close />
          </el-icon>
        </div>
      </div>
    </el-scrollbar>
  </div>
</template>

<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { Close } from '@element-plus/icons-vue'
import { useAppStore } from '@/store/app'

const route = useRoute()
const router = useRouter()
const app = useAppStore()

function activate(path: string) {
  if (route.path === path) {
    window.dispatchEvent(new CustomEvent('weftrix:route-reenter', { detail: { path } }))
    return
  }
  router.push(path)
}

function close(path: string) {
  const next = app.removeTab(path)
  if (route.path === path) {
    router.push(next ?? '/chat')
  }
}
</script>

<style scoped lang="scss">
.tabs-bar {
  flex-shrink: 0;
  padding: 6px 12px;
  background: var(--app-tabbar-bg);
  border-bottom: 1px solid var(--app-border);
}

.tabs-inner {
  display: flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}

.tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 9px;
  font-size: 12.5px;
  color: var(--app-text-2);
  cursor: pointer;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 6px;
  transition: all 0.18s;

  &:hover {
    color: var(--app-primary);
    border-color: var(--app-primary-soft);
  }

  &.active {
    color: var(--app-primary);
    background: var(--app-primary-soft);
    border-color: var(--app-primary-soft);
    font-weight: 600;

    .tab-dot {
      background: var(--app-primary);
    }
  }

  .tab-dot {
    width: 5px;
    height: 5px;
    background: var(--app-text-3);
    border-radius: 50%;
  }

  .tab-close {
    color: inherit;
    opacity: 0.55;
    border-radius: 50%;
    transition: all 0.15s;

    &:hover {
      opacity: 1;
      background: rgb(0 0 0 / 8%);
    }
  }
}
</style>
