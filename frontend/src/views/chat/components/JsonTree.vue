<template>
  <div class="json-view" :class="{ 'is-root': depth === 0 }">
    <template v-if="isArray">
      <div v-if="!value.length" class="json-empty">空数组 []</div>
      <template v-else>
        <div v-for="key in visibleKeys" :key="key" class="json-row">
          <span class="json-key json-index">[{{ key }}]</span>
          <JsonTree
            v-if="isComplex(value[key]) && depth < MAX_DEPTH"
            :value="value[key]"
            :depth="depth + 1"
          />
          <span v-else class="json-value" :class="valueClass(value[key])">
            {{ isComplex(value[key]) ? compact(value[key]) : preview(value[key]) }}
          </span>
        </div>
        <button v-if="hasMore" type="button" class="json-more" @click="showAll = true">
          显示剩余 {{ total - visibleKeys.length }} 项
        </button>
      </template>
    </template>

    <template v-else-if="isObject">
      <div v-if="!keys.length" class="json-empty">空对象 {}</div>
      <template v-else>
        <div v-for="key in visibleKeys" :key="key" class="json-row">
          <span class="json-key">{{ key }}</span>
          <JsonTree
            v-if="isComplex(value[key]) && depth < MAX_DEPTH"
            :value="value[key]"
            :depth="depth + 1"
          />
          <span v-else class="json-value" :class="valueClass(value[key])">
            {{ isComplex(value[key]) ? compact(value[key]) : preview(value[key]) }}
          </span>
        </div>
        <button v-if="hasMore" type="button" class="json-more" @click="showAll = true">
          显示剩余 {{ total - visibleKeys.length }} 项
        </button>
      </template>
    </template>

    <span v-else class="json-value" :class="valueClass(value)">{{ preview(value) }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

defineOptions({ name: 'JsonTree' })

const props = withDefaults(defineProps<{ value: any; depth?: number }>(), { depth: 0 })

const MAX_DEPTH = 4
const MAX_ITEMS = 24
const MAX_STRING = 360

const showAll = ref(false)

const isArray = computed(() => Array.isArray(props.value))
const isObject = computed(
  () => props.value !== null && typeof props.value === 'object' && !Array.isArray(props.value)
)
const keys = computed<string[]>(() =>
  isObject.value ? Object.keys(props.value as Record<string, any>) : []
)
const total = computed(() => (isArray.value ? props.value.length : keys.value.length))
const visibleKeys = computed<(string | number)[]>(() => {
  const list: (string | number)[] = isArray.value
    ? Array.from({ length: props.value.length }, (_, i) => i)
    : keys.value
  return showAll.value ? list : list.slice(0, MAX_ITEMS)
})
const hasMore = computed(() => visibleKeys.value.length < total.value)

function isComplex(value: any): boolean {
  return value !== null && typeof value === 'object'
}

function valueClass(value: any) {
  if (value === null) return 'is-null'
  if (typeof value === 'boolean') return 'is-bool'
  if (typeof value === 'number') return 'is-number'
  if (typeof value === 'string') return 'is-string'
  return ''
}

function preview(value: any): string {
  if (value === null) return 'null'
  if (value === undefined) return 'undefined'
  if (typeof value === 'string') {
    return value.length > MAX_STRING ? `${value.slice(0, MAX_STRING)}…` : value
  }
  return String(value)
}

function compact(value: any): string {
  try {
    const text = JSON.stringify(value)
    return text.length > MAX_STRING ? `${text.slice(0, MAX_STRING)}…` : text
  } catch {
    return String(value)
  }
}
</script>

<style scoped lang="scss">
.json-view {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 11.5px;
  line-height: 1.6;
}

.json-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  min-width: 0;
  padding: 1px 0;

  > .json-view {
    flex: 1;
    padding-left: 10px;
    border-left: 1px dashed #e2e8f2;
  }
}

.json-key {
  flex-shrink: 0;
  max-width: 42%;
  overflow: hidden;
  color: #64748b;
  text-overflow: ellipsis;
  white-space: nowrap;

  &::after {
    color: #cbd5e1;
    content: ':';
  }

  &.json-index {
    color: #94a3b8;
  }
}

.json-value {
  min-width: 0;
  color: #475569;
  overflow-wrap: anywhere;
  white-space: pre-wrap;

  &.is-string {
    color: #0f766e;
  }

  &.is-number {
    color: #2563eb;
  }

  &.is-bool {
    color: #7c3aed;
  }

  &.is-null {
    color: #94a3b8;
  }
}

.json-empty {
  padding: 2px 0;
  font-size: 11px;
  color: #94a3b8;
}

.json-more {
  align-self: flex-start;
  padding: 2px 8px;
  margin-top: 3px;
  font-family: inherit;
  font-size: 11px;
  color: #4778f5;
  cursor: pointer;
  background: rgb(71 120 245 / 8%);
  border: 0;
  border-radius: 6px;
}
</style>
