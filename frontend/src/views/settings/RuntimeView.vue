<template>
  <div class="runtime-view">
    <header class="rv-head">
      <div class="head-text">
        <h3>运行时</h3>
        <p>
          Agent 模式由平台运行时驱动。本地运行时首字更快、回复逐字输出；SDK 运行时能力最完整。
          切换后下一轮对话生效，已运行的会话不受影响。
        </p>
      </div>
      <div class="head-actions">
        <el-button :icon="Refresh" :disabled="saving" @click="load">刷新</el-button>
        <el-button type="primary" :loading="saving" :disabled="!dirty" @click="save">
          保存
        </el-button>
      </div>
    </header>

    <el-alert
      v-if="error"
      type="error"
      :closable="false"
      show-icon
      :title="error"
      class="rv-alert"
    />

    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon"><el-icon><Cpu /></el-icon></span>
          <div class="panel-text">
            <strong>运行模式</strong>
            <small>
              当前生效：{{ currentLabel }}
              <template v-if="info && info.env_default !== info.mode">
                · 环境默认：{{ info.env_default }}
              </template>
            </small>
          </div>
        </div>
        <el-tag v-if="dirty" type="warning" size="small" effect="plain" round>未保存</el-tag>
        <el-tag v-else type="success" size="small" effect="plain" round>已生效</el-tag>
      </div>

      <div class="mode-grid">
        <button
          v-for="item in options"
          :key="item.value"
          type="button"
          class="mode-card"
          :class="{
            active: draft === item.value,
            disabled: item.value === 'sdk' && info && !info.sdk_available
          }"
          :disabled="Boolean(info && item.value === 'sdk' && !info.sdk_available)"
          @click="draft = item.value"
        >
          <div class="mc-top">
            <span class="mc-radio" :class="{ checked: draft === item.value }" />
            <strong>{{ item.label }}</strong>
            <el-tag
              v-if="info && info.mode === item.value"
              size="small"
              effect="plain"
              round
              class="mc-tag"
            >
              生效中
            </el-tag>
          </div>
          <p>{{ item.description }}</p>
        </button>
      </div>

      <div v-if="info && !info.sdk_available" class="mode-hint">
        <el-icon><WarningFilled /></el-icon>
        <span>未检测到 deepseek-harness-sdk，SDK 运行时不可用，只能使用本地运行时。</span>
      </div>

      <div class="mode-note">
        <el-icon><InfoFilled /></el-icon>
        <span>
          更换运行模式不会中断正在执行的对话；新模式下首次回复可能略慢（本地运行时需初始化工具）。
        </span>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Cpu, InfoFilled, Refresh, WarningFilled } from '@element-plus/icons-vue'
import { fetchRuntimeSetting, saveRuntimeSetting } from '@/api/runtime'
import type { RuntimeModeOption, RuntimeSettingInfo } from '@/types'

const info = ref<RuntimeSettingInfo | null>(null)
const draft = ref('local')
const saving = ref(false)
const error = ref('')

const options = computed<RuntimeModeOption[]>(() => info.value?.modes || [])
const dirty = computed(() => Boolean(info.value && draft.value !== info.value.mode))
const currentLabel = computed(
  () => options.value.find((item) => item.value === info.value?.mode)?.label || info.value?.mode || '—'
)

async function load() {
  error.value = ''
  try {
    const res = await fetchRuntimeSetting()
    info.value = res.data
    draft.value = res.data.mode
  } catch (err) {
    error.value = (err as Error)?.message || '读取运行时设置失败'
  }
}

async function save() {
  if (!dirty.value) return
  saving.value = true
  try {
    const res = await saveRuntimeSetting(draft.value)
    info.value = res.data
    draft.value = res.data.mode
    ElMessage.success('运行时已切换，下一轮对话生效')
  } catch (err) {
    const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    ElMessage.error(detail || '保存失败，请稍后重试')
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped lang="scss">
.runtime-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.rv-head {
  display: flex;
  gap: 16px;
  align-items: flex-start;
  justify-content: space-between;

  .head-text h3 {
    margin: 0;
    font-size: 16px;
    font-weight: 700;
    color: var(--app-text);
  }

  .head-text p {
    max-width: 760px;
    margin: 6px 0 0;
    font-size: 12.5px;
    line-height: 1.7;
    color: var(--app-text-2);
  }

  .head-actions {
    display: flex;
    flex: none;
    gap: 8px;
  }
}

.rv-alert {
  border-radius: 10px;
}

.panel {
  padding: 16px 18px 18px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 14px;
}

.panel-head {
  display: flex;
  gap: 12px;
  align-items: center;
  padding-bottom: 12px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--app-border);
}

.panel-title {
  display: flex;
  gap: 10px;
  align-items: center;

  .panel-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    color: #6366f1;
    background: rgb(99 102 241 / 12%);
    border-radius: 10px;
  }

  .panel-text {
    display: flex;
    flex-direction: column;
    gap: 2px;

    strong {
      font-size: 13.5px;
      color: var(--app-text);
    }

    small {
      font-size: 11.5px;
      color: var(--app-text-3);
    }
  }
}

.mode-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 12px;
}

.mode-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px 16px;
  text-align: left;
  cursor: pointer;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 12px;
  transition: all 0.16s ease;

  &:hover:not(:disabled) {
    border-color: var(--app-primary);
    background: var(--app-surface-hover);
  }

  &.active {
    background: rgb(99 102 241 / 8%);
    border-color: var(--app-primary);
    box-shadow: 0 0 0 1px var(--app-primary) inset;
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.55;
  }

  .mc-top {
    display: flex;
    gap: 8px;
    align-items: center;

    strong {
      font-size: 13px;
      color: var(--app-text);
    }
  }

  .mc-tag {
    margin-left: auto;
  }

  p {
    margin: 0;
    font-size: 12px;
    line-height: 1.7;
    color: var(--app-text-2);
  }
}

.mc-radio {
  flex: none;
  width: 14px;
  height: 14px;
  border: 1.5px solid var(--app-border-strong);
  border-radius: 50%;

  &.checked {
    background: var(--app-primary);
    border-color: var(--app-primary);
    box-shadow: 0 0 0 3px rgb(99 102 241 / 18%);
  }
}

.mode-hint,
.mode-note {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 9px 12px;
  margin-top: 12px;
  font-size: 12px;
  line-height: 1.6;
  border-radius: 9px;

  .el-icon {
    flex: none;
    margin-top: 2px;
  }
}

.mode-hint {
  color: #b45309;
  background: rgb(245 158 11 / 10%);
  border: 1px solid rgb(245 158 11 / 28%);
}

.mode-note {
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
}
</style>
