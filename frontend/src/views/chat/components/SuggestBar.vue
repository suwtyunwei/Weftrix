<template>
  <div v-if="visible" class="suggest-bar" data-testid="suggest-bar">
    <span class="suggest-label">
      <el-icon :size="13"><Opportunity /></el-icon>
      猜你想问
    </span>
    <div class="suggest-chips">
      <button
        v-for="(item, i) in items"
        :key="i"
        type="button"
        class="suggest-chip"
        data-testid="suggest-chip"
        :title="item.question"
        @click="$emit('select', item.question)"
      >
        <span class="chip-text">{{ item.question }}</span>
      </button>
      <button
        type="button"
        class="suggest-refresh"
        data-testid="suggest-refresh"
        :disabled="loading"
        title="换一批推荐问题"
        aria-label="换一批推荐问题"
        @click="load(true)"
      >
        <el-icon :size="13" :class="{ spinning: loading }"><Refresh /></el-icon>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { Opportunity, Refresh } from '@element-plus/icons-vue'
import { getSuggestQuestions, type SuggestQuestion } from '@/api/suggest'

const props = defineProps<{
  /** 当前会话 id；为空（未进入会话）时不展示 */
  sessionId?: string | null
}>()

const emit = defineEmits<{
  (e: 'select', question: string): void
}>()

const items = ref<SuggestQuestion[]>([])
const loading = ref(false)
const visible = ref(false)

async function load(refresh = false) {
  if (!props.sessionId) {
    visible.value = false
    items.value = []
    return
  }
  loading.value = true
  try {
    const res = await getSuggestQuestions(props.sessionId, refresh)
    // 开关关闭或知识库无内容时整体隐藏，不占输入区空间
    visible.value = Boolean(res.data?.enabled && res.data?.items?.length)
    items.value = res.data?.items ?? []
  } catch {
    // 推荐是增强能力：失败静默隐藏，不影响正常对话
    visible.value = false
    items.value = []
  } finally {
    loading.value = false
  }
}

watch(
  () => props.sessionId,
  () => load(),
  { immediate: true }
)

defineExpose({ load })
</script>

<style scoped lang="scss">
.suggest-bar {
  display: flex;
  flex: none;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 6px;
  padding: 0 16px;
}

.suggest-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: none;
  padding: 5px 0;
  font-size: 12px;
  color: var(--app-text-3);
  white-space: nowrap;
}

.suggest-chips {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.suggest-chip {
  max-width: 100%;
  padding: 4px 12px;
  overflow: hidden;
  font-size: 12.5px;
  line-height: 20px;
  color: var(--app-text-2);
  text-align: left;
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 999px;
  transition:
    color 0.16s ease,
    border-color 0.16s ease,
    background 0.16s ease,
    box-shadow 0.16s ease;

  .chip-text {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    max-width: 320px;
  }

  &:hover {
    color: var(--app-primary);
    border-color: color-mix(in srgb, var(--app-primary) 40%, var(--app-border));
    background: color-mix(in srgb, var(--app-primary) 6%, var(--app-surface));
    box-shadow: 0 2px 10px rgb(93 135 255 / 10%);
  }

  &:active {
    transform: translateY(1px);
  }
}

.suggest-refresh {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 28px;
  height: 28px;
  cursor: pointer;
  color: var(--app-text-3);
  background: var(--app-surface);
  border: 1px dashed var(--app-border);
  border-radius: 50%;
  transition:
    color 0.16s ease,
    border-color 0.16s ease,
    transform 0.16s ease;

  &:hover:not(:disabled) {
    color: var(--app-primary);
    border-color: color-mix(in srgb, var(--app-primary) 40%, var(--app-border));
    transform: rotate(30deg);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.55;
  }

  .spinning {
    animation: suggest-spin 0.8s linear infinite;
  }
}

@keyframes suggest-spin {
  to {
    transform: rotate(360deg);
  }
}

/* 窄屏：标签收进同一行左侧，芯片允许整行换行 */
@media (max-width: 640px) {
  .suggest-bar {
    flex-direction: column;
    gap: 6px;
  }

  .suggest-label {
    padding: 0;
  }

  .suggest-chip .chip-text {
    max-width: 60vw;
  }
}
</style>
