<template>
  <div class="tool-group" :class="`is-${groupStatus}`">
    <div
      v-if="entries.length > 1"
      class="tool-group-head"
      role="button"
      tabindex="0"
      :aria-expanded="!groupCollapsed"
      @click="groupCollapsed = !groupCollapsed"
      @keydown.enter.prevent="groupCollapsed = !groupCollapsed"
      @keydown.space.prevent="groupCollapsed = !groupCollapsed"
    >
      <span class="group-mark"></span>
      <span class="group-title">工具调用</span>
      <span class="group-count">{{ entries.length }} 次</span>
      <span class="group-names" :title="names.join('、')">{{ groupNames }}</span>
      <span class="group-status" :class="groupStatus">{{ groupStatusText }}</span>
      <el-icon class="group-toggle" :class="{ rotated: groupCollapsed }"><ArrowDown /></el-icon>
    </div>

    <div v-show="!groupCollapsed" class="tool-group-list">
      <div
        v-for="(entry, ordinal) in entries"
        :key="entry.key"
        class="tool-call-item"
        :class="[`is-${status(entry.block)}`, { 'in-group': entries.length > 1 }]"
      >
        <div
          class="tool-call-head"
          role="button"
          tabindex="0"
          :aria-expanded="isOpen(entry)"
          @click="toggle(entry)"
          @keydown.enter.prevent="toggle(entry)"
          @keydown.space.prevent="toggle(entry)"
        >
          <span v-if="entries.length > 1" class="tool-step">{{ ordinal + 1 }}</span>
          <span class="tool-call-icon">
            <el-icon v-if="status(entry.block) === 'running'" class="tool-spin"><Loading /></el-icon>
            <el-icon v-else-if="status(entry.block) === 'error'"><WarningFilled /></el-icon>
            <el-icon v-else><Check /></el-icon>
          </span>
          <span class="tool-call-title">
            <span class="tool-call-name">{{ label(entry.block) }}</span>
            <span class="tool-call-summary">{{ summary(entry) }}</span>
          </span>
          <span class="tool-call-status" :class="status(entry.block)">
            {{ statusText(entry.block) }}
          </span>
          <button
            type="button"
            class="tool-call-expand"
            :class="{ expanded: isOpen(entry) }"
            :aria-label="isOpen(entry) ? '收起工具详情' : '展开工具详情'"
            @click.stop="toggle(entry)"
          >
            <span>{{ isOpen(entry) ? '收起' : '详情' }}</span>
            <el-icon><ArrowDown /></el-icon>
          </button>
        </div>

        <div v-show="isOpen(entry)" class="tool-call-body">
          <div class="tool-section">
            <div class="tool-section-head">
              <span>调用参数</span>
              <span v-if="!argsText(entry.block)" class="tool-section-empty">无</span>
            </div>
            <pre v-if="argsText(entry.block)" class="tool-code tool-args">{{ argsText(entry.block) }}</pre>
          </div>

          <div class="tool-section">
            <div class="tool-section-head">
              <span>返回结果</span>
              <span v-if="status(entry.block) === 'running'" class="tool-section-live">执行中…</span>
            </div>

            <div v-if="status(entry.block) === 'running'" class="tool-result-state running">
              <el-icon class="is-loading"><Loading /></el-icon>
              <span>工具正在执行，等待返回…</span>
            </div>

            <div v-else-if="parsed(entry).kind === 'empty'" class="tool-result-state empty">
              <span class="state-dot"></span>
              <span>{{ status(entry.block) === 'error' ? '调用失败，工具未返回内容' : '空结果：工具未返回内容' }}</span>
            </div>

            <template v-else>
              <div v-if="status(entry.block) === 'error'" class="tool-result-alert">
                <el-icon><WarningFilled /></el-icon>
                <span>调用失败</span>
              </div>
              <div v-if="parsed(entry).kind === 'json' && !rawOpen[entry.key]" class="tool-json-wrap">
                <JsonTree :value="parsed(entry).value" />
              </div>
              <pre
                v-else
                class="tool-code"
                :class="{ error: status(entry.block) === 'error' }"
              >{{ viewText(entry) }}</pre>

              <div class="tool-result-actions">
                <button
                  v-if="parsed(entry).kind === 'json'"
                  type="button"
                  class="tool-result-action"
                  @click="rawOpen[entry.key] = !rawOpen[entry.key]"
                >
                  {{ rawOpen[entry.key] ? '结构化视图' : '查看完整 JSON' }}
                </button>
                <button
                  v-if="parsed(entry).kind === 'text' && isLongText(entry)"
                  type="button"
                  class="tool-result-action"
                  @click="textOpen[entry.key] = !textOpen[entry.key]"
                >
                  {{ textOpen[entry.key] ? '收起' : '展开全文' }}
                </button>
              </div>
            </template>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ArrowDown, Check, Loading, WarningFilled } from '@element-plus/icons-vue'
import type { ContentBlock } from '@/types'
import JsonTree from './JsonTree.vue'

export interface ToolEntry {
  block: ContentBlock
  index: number
  key: string
}

const props = defineProps<{ entries: ToolEntry[] }>()

const TEXT_LIMIT = 1200

const STATUS: Record<string, 'success' | 'error' | 'running'> = {
  success: 'success',
  ok: 'success',
  done: 'success',
  completed: 'success',
  error: 'error',
  failed: 'error',
  fail: 'error',
  running: 'running',
  pending: 'running'
}

const open = reactive<Record<string, boolean>>({})
const rawOpen = reactive<Record<string, boolean>>({})
const textOpen = reactive<Record<string, boolean>>({})
const groupCollapsed = ref(false)

function status(b: ContentBlock): 'success' | 'error' | 'running' {
  return STATUS[String(b.status ?? '').toLowerCase()] ?? 'success'
}

function statusText(b: ContentBlock) {
  const s = status(b)
  return s === 'running' ? '执行中' : s === 'error' ? '失败' : '成功'
}

function label(b: ContentBlock) {
  return String(b.label ?? b.name ?? 'MCP 工具')
}

function argsRaw(b: ContentBlock) {
  return b.arguments ?? b.args ?? b.input
}

function resultRaw(b: ContentBlock) {
  return b.result ?? b.output ?? b.content
}

function isJsonLike(text: string) {
  const t = text.trim()
  return (t.startsWith('{') && t.endsWith('}')) || (t.startsWith('[') && t.endsWith(']'))
}

/** MCP 常见包装 {content:[{type:'text',text:'...'}]}：抽出可读正文 */
function unwrapMcp(value: any): any {
  if (
    value &&
    typeof value === 'object' &&
    Array.isArray(value.content) &&
    value.content.length > 0 &&
    value.content.every(
      (item: any) => item && item.type === 'text' && typeof item.text === 'string'
    )
  ) {
    return value.content.map((item: any) => item.text).join('\n\n')
  }
  return value
}

interface ParsedResult {
  kind: 'empty' | 'json' | 'text'
  value?: any
  text?: string
}

/** 语义空值：null / 空串 / 空数组 / 空对象，以及 {"result":"","warnings":null} 这类包装 */
function isEmptyValue(value: any): boolean {
  if (value === null || value === undefined || value === '') return true
  if (Array.isArray(value)) return value.length === 0
  if (typeof value === 'object') return Object.values(value).every(isEmptyValue)
  return false
}

function parseResult(raw: any): ParsedResult {
  if (raw === undefined || raw === null) return { kind: 'empty' }
  let value = raw
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if (!trimmed) return { kind: 'empty' }
    if (isJsonLike(trimmed)) {
      try {
        value = JSON.parse(trimmed)
      } catch {
        return { kind: 'text', text: value }
      }
    } else {
      return { kind: 'text', text: value }
    }
  }
  value = unwrapMcp(value)
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if (!trimmed) return { kind: 'empty' }
    if (isJsonLike(trimmed)) {
      try {
        value = JSON.parse(trimmed)
      } catch {
        return { kind: 'text', text: value }
      }
    } else {
      return { kind: 'text', text: value }
    }
  }
  if (value !== null && typeof value === 'object') {
    if (isEmptyValue(value)) return { kind: 'empty', text: Array.isArray(value) ? '[]' : '{}' }
    return { kind: 'json', value }
  }
  return { kind: 'text', text: String(value) }
}

const parsedMap = computed<Record<string, ParsedResult>>(() => {
  const map: Record<string, ParsedResult> = {}
  for (const entry of props.entries) map[entry.key] = parseResult(resultRaw(entry.block))
  return map
})

function parsed(entry: ToolEntry): ParsedResult {
  return parsedMap.value[entry.key] ?? { kind: 'empty' }
}

function pretty(value: any): string {
  if (value === undefined || value === null || value === '') return ''
  let text = typeof value === 'string' ? value : JSON.stringify(value, null, 2)
  if (typeof text !== 'string') return ''
  const trimmed = text.trim()
  if (isJsonLike(trimmed)) {
    try {
      text = JSON.stringify(JSON.parse(trimmed), null, 2)
    } catch {
      /* 非法 JSON 保持原文 */
    }
  }
  return text
}

function argsText(b: ContentBlock): string {
  return pretty(argsRaw(b))
}

function viewText(entry: ToolEntry): string {
  const p = parsed(entry)
  if (p.kind === 'json') return pretty(resultRaw(entry.block))
  const text = p.text ?? ''
  return textOpen[entry.key] || text.length <= TEXT_LIMIT
    ? text
    : `${text.slice(0, TEXT_LIMIT)}…`
}

function isLongText(entry: ToolEntry): boolean {
  return (parsed(entry).text ?? '').length > TEXT_LIMIT
}

function oneLine(text: string) {
  const line = text.split(/\r?\n/).find((item) => item.trim())?.trim() ?? ''
  return line.length > 140 ? `${line.slice(0, 140)}…` : line
}

function summary(entry: ToolEntry): string {
  const b = entry.block
  if (status(b) === 'running') {
    const args = argsText(b)
    return args ? `参数：${oneLine(args)}` : '正在调用工具…'
  }
  const p = parsed(entry)
  if (p.kind === 'empty') return status(b) === 'error' ? '调用失败，请查看详情' : '空结果'
  if (p.kind === 'json') return `${Array.isArray(p.value) ? '数组' : '对象'} · ${Object.keys(p.value ?? {}).length || p.value.length || 0} 项`
  return oneLine(p.text ?? '') || (status(b) === 'error' ? '调用失败' : '调用完成')
}

function isOpen(entry: ToolEntry) {
  return Boolean(open[entry.key])
}

function toggle(entry: ToolEntry) {
  open[entry.key] = !open[entry.key]
}

const groupStatus = computed<'success' | 'error' | 'running'>(() => {
  if (props.entries.some((entry) => status(entry.block) === 'running')) return 'running'
  if (props.entries.some((entry) => status(entry.block) === 'error')) return 'error'
  return 'success'
})

const groupStatusText = computed(() => {
  if (groupStatus.value === 'running') return '执行中'
  if (groupStatus.value === 'error') {
    const failed = props.entries.filter((entry) => status(entry.block) === 'error').length
    return failed === props.entries.length ? '失败' : '部分失败'
  }
  return '已完成'
})

const names = computed(() => [...new Set(props.entries.map((entry) => label(entry.block)))])
const groupNames = computed(() => {
  const shown = names.value.slice(0, 3).join(' · ')
  return names.value.length > 3 ? `${shown} 等 ${names.value.length} 个` : shown
})
</script>

<style scoped lang="scss">
.tool-group {
  margin-bottom: 10px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e5ecf8;
  border-radius: 12px;
  box-shadow: 0 3px 12px rgb(38 70 120 / 3%);
  transition: border-color 0.18s ease, box-shadow 0.18s ease;

  &:hover {
    border-color: rgb(99 102 241 / 24%);
    box-shadow: 0 6px 18px rgb(56 89 190 / 6%);
  }

  &.is-running {
    border-color: rgb(57 120 246 / 30%);
    box-shadow: 0 3px 14px rgb(57 120 246 / 8%);
  }

  &.is-error {
    border-color: rgb(240 98 112 / 28%);
  }
}

.tool-group-head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  padding: 6px 12px;
  cursor: pointer;
  user-select: none;
  background: linear-gradient(90deg, rgb(240 249 255 / 85%) 0%, rgb(248 250 255 / 40%) 100%);
  border-bottom: 1px solid #eef2f9;
  outline: none;

  &:focus-visible {
    box-shadow: inset 0 0 0 2px rgb(57 120 246 / 35%);
  }
}

.group-mark {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #94a3b8;

  .is-running & {
    background: #3981f6;
    box-shadow: 0 0 0 3px rgb(57 120 246 / 14%);
    animation: group-pulse 1.2s ease-in-out infinite;
  }

  .is-error & {
    background: #e05a69;
  }

  .is-success & {
    background: #14a37f;
  }
}

.group-title {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 600;
  color: #344763;
}

.group-count {
  flex-shrink: 0;
  padding: 1px 7px;
  font-size: 10px;
  font-weight: 600;
  color: #4778f5;
  background: rgb(71 120 245 / 9%);
  border-radius: 999px;
}

.group-names {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 10.5px;
  color: #8b9ab1;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.group-status {
  flex-shrink: 0;
  font-size: 10.5px;
  font-weight: 600;

  &.running {
    color: #3479e8;
  }

  &.success {
    color: #14a37f;
  }

  &.error {
    color: #e05a69;
  }
}

.group-toggle {
  flex-shrink: 0;
  font-size: 12px;
  color: #93a0b4;
  transition: transform 0.18s ease;

  &.rotated {
    transform: rotate(-90deg);
  }
}

@keyframes group-pulse {
  0%,
  100% {
    opacity: 0.55;
  }

  50% {
    opacity: 1;
  }
}

.tool-group-list {
  display: flex;
  flex-direction: column;
}

.tool-call-item {
  background: transparent;
  border: 0;
  box-shadow: none;

  & + .tool-call-item {
    border-top: 1px dashed #edf0f6;
  }

  &.is-running {
    background: linear-gradient(90deg, rgb(57 120 246 / 3%) 0%, transparent 60%);
  }

  &.is-error {
    background: linear-gradient(90deg, rgb(240 98 112 / 3%) 0%, transparent 60%);
  }
}

.tool-call-head {
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 42px;
  padding: 7px 12px;
  cursor: pointer;
  user-select: none;
  outline: none;

  &:focus-visible {
    box-shadow: inset 0 0 0 2px rgb(57 120 246 / 40%);
  }
}

.tool-step {
  flex-shrink: 0;
  width: 18px;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 10px;
  color: #a3aec0;
  text-align: center;
}

.tool-call-icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-size: 13px;
  color: #fff;
  background: linear-gradient(145deg, #45b9f0 0%, #4778f5 100%);
  border-radius: 7px;
  box-shadow: 0 2px 6px rgb(71 120 245 / 24%);

  .is-success & {
    background: linear-gradient(145deg, #35c9a6 0%, #149b78 100%);
    box-shadow: 0 2px 6px rgb(20 155 120 / 22%);
  }

  .is-error & {
    background: linear-gradient(145deg, #f58a94 0%, #e05a69 100%);
    box-shadow: 0 2px 6px rgb(224 90 105 / 22%);
  }
}

.tool-spin {
  animation: tool-spin 1s linear infinite;
}

@keyframes tool-spin {
  to {
    transform: rotate(360deg);
  }
}

.tool-call-title {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.tool-call-name {
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12.5px;
  font-weight: 600;
  color: #344763;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tool-call-summary {
  overflow: hidden;
  font-size: 11px;
  line-height: 1.5;
  color: #8b9ab1;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tool-call-status {
  flex-shrink: 0;
  padding: 3px 9px;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.4;
  border-radius: 999px;

  &.running {
    color: #3479e8;
    background: #edf4ff;
  }

  &.success {
    color: #149b78;
    background: #e6f8f2;
  }

  &.error {
    color: #e05a69;
    background: #fff0f1;
  }
}

.tool-call-expand {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 3px;
  padding: 4px 7px;
  font-family: inherit;
  font-size: 10.5px;
  color: #93a0b4;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 7px;
  transition: color 0.16s ease, background-color 0.16s ease;

  .el-icon {
    font-size: 10px;
    transition: transform 0.18s ease;
  }

  &.expanded .el-icon {
    transform: rotate(180deg);
  }

  &:hover {
    color: #4778f5;
    background: rgb(71 120 245 / 8%);
  }
}

.tool-call-body {
  padding: 2px 12px 11px 45px;
  border-top: 1px dashed #edf0f6;
}

.tool-section {
  margin-top: 9px;
}

.tool-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 5px;
  font-size: 11px;
  font-weight: 600;
  color: #647493;
}

.tool-section-empty {
  font-weight: 400;
  color: #aab4c4;
}

.tool-section-live {
  font-weight: 500;
  color: #3479e8;
}

.tool-code {
  max-height: 260px;
  padding: 9px 11px;
  margin: 0;
  overflow: auto;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 11px;
  line-height: 1.65;
  color: #596a86;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: #f8faff;
  border: 1px solid #eef2f9;
  border-radius: 8px;
  scrollbar-width: thin;

  &.error {
    color: #b44856;
    background: #fff8f9;
    border-color: #fbe3e6;
  }
}

.tool-args {
  max-height: 180px;
}

.tool-json-wrap {
  max-height: 320px;
  padding: 9px 11px;
  overflow: auto;
  background: #f8faff;
  border: 1px solid #eef2f9;
  border-radius: 8px;
  scrollbar-width: thin;
}

.tool-result-state {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 9px 11px;
  font-size: 11.5px;
  border-radius: 8px;

  &.running {
    color: #3479e8;
    background: #f2f7ff;
    border: 1px solid #dfeafe;
  }

  &.empty {
    color: #8b9ab1;
    background: #f9fbfe;
    border: 1px dashed #e7edf8;
  }

  .state-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #b6c0d0;

    .is-error & {
      background: #e05a69;
    }
  }
}

.tool-result-alert {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  margin-bottom: 6px;
  font-size: 11px;
  font-weight: 600;
  color: #b44856;
  background: #fff0f1;
  border-radius: 6px;
}

.tool-result-actions {
  display: flex;
  gap: 8px;
  margin-top: 6px;
}

.tool-result-action {
  padding: 2px 8px;
  font-family: inherit;
  font-size: 10.5px;
  color: #4778f5;
  cursor: pointer;
  background: rgb(71 120 245 / 8%);
  border: 0;
  border-radius: 6px;
  transition: background-color 0.16s ease;

  &:hover {
    background: rgb(71 120 245 / 14%);
  }
}
</style>
