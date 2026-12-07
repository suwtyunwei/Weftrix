<template>
  <div class="code-panel">
    <div class="cp-head">
      <span class="cp-lang">{{ label || language }}</span>
      <button type="button" class="cp-copy" @click="copy">
        {{ copied ? '已复制' : '复制代码' }}
      </button>
    </div>
    <pre class="cp-body"><code v-html="html" /></pre>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

const props = withDefaults(
  defineProps<{ code: string; language?: string; label?: string }>(),
  { language: 'text', label: '' }
)

const copied = ref(false)
let timer: number | undefined

const KEYWORDS = [
  'import', 'from', 'def', 'class', 'return', 'async', 'await', 'for', 'in',
  'if', 'else', 'elif', 'with', 'as', 'try', 'except', 'const', 'let', 'var',
  'function', 'new', 'export', 'default', 'true', 'false', 'null', 'None',
  'True', 'False', 'curl', 'then', 'catch', 'throw', 'interface', 'type',
  // Java / Go 常用关键字
  'package', 'public', 'static', 'void', 'extends', 'implements', 'final',
  'func', 'defer', 'range', 'struct', 'chan', 'map', 'any', 'nil', 'byte',
  'string', 'go', 'select', 'switch', 'case', 'break', 'continue'
].join('|')

const TOKEN_RE = new RegExp(
  `(#[^\\n]*|//[^\\n]*|"(?:\\\\.|[^"\\\\])*"|'(?:\\\\.|[^'\\\\])*'|` +
    '`(?:\\\\.|[^`\\\\])*`' +
    `|\\b\\d+(?:\\.\\d+)?\\b|\\b(?:${KEYWORDS})\\b)`,
  'g'
)

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

function highlight(code: string): string {
  const escaped = escapeHtml(code || '')
  return escaped.replace(TOKEN_RE, (token) => {
    if (token.startsWith('#') || token.startsWith('//')) {
      return `<span class="tok-com">${token}</span>`
    }
    if (/^["'`]/.test(token)) {
      return `<span class="tok-str">${token}</span>`
    }
    if (/^\d/.test(token)) {
      return `<span class="tok-num">${token}</span>`
    }
    return `<span class="tok-kw">${token}</span>`
  })
}

const html = computed(() => highlight(props.code))

async function copy() {
  try {
    await navigator.clipboard.writeText(props.code)
  } catch {
    const area = document.createElement('textarea')
    area.value = props.code
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    document.execCommand('copy')
    document.body.removeChild(area)
  }
  copied.value = true
  window.clearTimeout(timer)
  timer = window.setTimeout(() => (copied.value = false), 1600)
}
</script>

<style scoped lang="scss">
.code-panel {
  overflow: hidden;
  background: #0f172a;
  border: 1px solid rgb(148 163 184 / 18%);
  border-radius: 12px;
}

.cp-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  background: rgb(148 163 184 / 8%);
  border-bottom: 1px solid rgb(148 163 184 / 12%);
}

.cp-lang {
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
  text-transform: uppercase;
  letter-spacing: 0.6px;
}

.cp-copy {
  padding: 3px 10px;
  font-size: 11px;
  color: #cbd5e1;
  cursor: pointer;
  background: rgb(148 163 184 / 12%);
  border: 1px solid rgb(148 163 184 / 20%);
  border-radius: 6px;
  transition: background-color 0.16s, color 0.16s;

  &:hover {
    color: #fff;
    background: rgb(59 130 246 / 30%);
  }
}

.cp-body {
  max-height: 360px;
  padding: 14px 16px;
  margin: 0;
  overflow: auto;
  font-family: 'JetBrains Mono', 'SFMono-Regular', Consolas, Menlo, monospace;
  font-size: 12.5px;
  line-height: 1.7;
  color: #e2e8f0;
  white-space: pre;

  code {
    font-family: inherit;
  }

  :deep(.tok-str) {
    color: #86efac;
  }

  :deep(.tok-com) {
    color: #64748b;
    font-style: italic;
  }

  :deep(.tok-num) {
    color: #fbbf24;
  }

  :deep(.tok-kw) {
    color: #93c5fd;
    font-weight: 600;
  }
}
</style>
