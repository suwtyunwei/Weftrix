<template>
  <div
    ref="root"
    class="prompt-editor"
    :class="{ 'is-fullscreen': fullscreen, 'is-resizing': dragging }"
    :style="rootStyle"
  >
    <div class="pe-bar">
      <span class="pe-badge">PROMPT</span>
      <span class="pe-hint">角色 · 目标 · 边界 · 输出格式</span>
      <span class="pe-count">{{ count }} 字符</span>
      <el-button
        v-if="showFullscreen && !fullscreen"
        class="pe-full"
        link
        type="primary"
        size="small"
        @click="emit('fullscreen')"
      >
        <el-icon><FullScreen /></el-icon>
        全屏编辑
      </el-button>
    </div>

    <el-input
      :model-value="modelValue"
      class="pe-input"
      type="textarea"
      resize="none"
      spellcheck="false"
      :placeholder="placeholder"
      @update:model-value="onInput"
    />

    <div
      v-if="!fullscreen"
      class="pe-resize"
      title="拖动调整高度，双击恢复自适应"
      @mousedown.prevent="startResize"
      @dblclick="resetHeight"
    >
      <span class="pe-grip" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { FullScreen } from '@element-plus/icons-vue'

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    fullscreen?: boolean
    showFullscreen?: boolean
    minHeight?: number
  }>(),
  {
    placeholder: '描述智能体的角色、目标、行为边界与输出格式…',
    fullscreen: false,
    showFullscreen: true,
    minHeight: 220
  }
)

const emit = defineEmits<{
  'update:modelValue': [value: string]
  fullscreen: []
}>()

const root = ref<HTMLElement | null>(null)
const height = ref(0)
const dragging = ref(false)
const count = computed(() => (props.modelValue || '').length)
const rootStyle = computed(() =>
  !props.fullscreen && height.value
    ? { height: `${height.value}px`, flex: '0 0 auto' }
    : {}
)

let startY = 0
let startHeight = 0
let maxHeight = 0

function onInput(value: string) {
  emit('update:modelValue', value)
}

function onMove(event: MouseEvent) {
  if (!dragging.value) return
  const next = Math.min(
    Math.max(startHeight + (event.clientY - startY), props.minHeight),
    maxHeight
  )
  height.value = Math.round(next)
}

function stopResize() {
  if (!dragging.value) return
  dragging.value = false
  document.body.style.userSelect = ''
  window.removeEventListener('mousemove', onMove)
  window.removeEventListener('mouseup', stopResize)
}

function startResize(event: MouseEvent) {
  if (!root.value) return
  startY = event.clientY
  startHeight = root.value.offsetHeight
  maxHeight = Math.max(props.minHeight + 120, Math.round(window.innerHeight * 0.68))
  dragging.value = true
  document.body.style.userSelect = 'none'
  window.addEventListener('mousemove', onMove)
  window.addEventListener('mouseup', stopResize)
}

function resetHeight() {
  height.value = 0
}

onBeforeUnmount(stopResize)
</script>

<style scoped lang="scss">
.prompt-editor {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 220px;
  overflow: hidden;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-lg);
  transition: border-color 0.18s ease, box-shadow 0.18s ease;
}

.prompt-editor:focus-within {
  border-color: var(--el-color-primary);
  box-shadow: 0 0 0 3px var(--el-color-primary-light-9);
}

.pe-bar {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
  min-height: 38px;
  padding: 8px 12px;
  background: var(--app-surface-soft);
  border-bottom: 1px solid var(--app-border);
}

.pe-badge {
  padding: 2px 8px;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--el-color-primary);
  white-space: nowrap;
  background: var(--el-color-primary-light-9);
  border-radius: 999px;
}

.pe-hint {
  overflow: hidden;
  font-size: 12px;
  color: var(--app-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pe-count {
  margin-left: auto;
  font-size: 12px;
  color: var(--app-text-3);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.pe-full {
  flex: none;
  margin-left: 4px;
}

.pe-input {
  display: flex;
  flex: 1;
  min-height: 0;
}

.pe-input :deep(.el-textarea) {
  display: flex;
  flex: 1;
  height: 100%;
}

.pe-input :deep(.el-textarea__inner) {
  flex: 1;
  height: 100%;
  min-height: 0 !important;
  padding: 18px 20px;
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
  font-size: 13.5px;
  line-height: 1.8;
  color: var(--app-text-1);
  resize: none;
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
  scrollbar-color: var(--app-border-strong) transparent;
  scrollbar-width: thin;
}

.pe-input :deep(.el-textarea__inner)::placeholder {
  color: var(--app-text-3);
}

.pe-input :deep(.el-textarea__inner)::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

.pe-input :deep(.el-textarea__inner)::-webkit-scrollbar-thumb {
  background: var(--app-border-strong);
  background-clip: padding-box;
  border: 2px solid transparent;
  border-radius: 999px;
}

.pe-input :deep(.el-textarea__inner)::-webkit-scrollbar-thumb:hover {
  background: var(--app-text-3);
  background-clip: padding-box;
}

.pe-input :deep(.el-textarea__inner)::-webkit-scrollbar-track {
  background: transparent;
}

.pe-resize {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  height: 14px;
  cursor: ns-resize;
  border-top: 1px solid transparent;
  transition: background-color 0.16s ease, border-color 0.16s ease;
}

.pe-resize:hover {
  background: var(--app-surface-soft);
  border-top-color: var(--app-border);
}

.pe-grip {
  width: 44px;
  height: 3px;
  background: var(--app-border-strong);
  border-radius: 999px;
  transition: width 0.16s ease, background-color 0.16s ease;
}

.pe-resize:hover .pe-grip {
  width: 56px;
  background: var(--el-color-primary);
}

.prompt-editor.is-fullscreen {
  height: 100%;
  min-height: 0;
}

.prompt-editor.is-resizing {
  transition: none;
  user-select: none;
}

@media (max-width: 720px) {
  .pe-hint {
    display: none;
  }
}
</style>
