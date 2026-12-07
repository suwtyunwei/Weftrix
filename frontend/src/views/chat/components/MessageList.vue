<template>
  <el-scrollbar
    ref="scrollbarRef"
    class="message-scroll"
    wrap-class="message-wrap"
    @scroll="handleScroll"
    @wheel.passive="handleWheel"
  >
    <div class="message-list">
      <!-- 空状态：与 Weftrix 智能助手一致的欢迎视图 -->
      <div v-if="!messages.length" class="empty-state">
        <div class="empty-icon-wrap">
          <div class="empty-icon-glow"></div>
          <svg class="empty-bot-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
            <path d="M12 2v3M8 5h8a4 4 0 0 1 4 4v6a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4Z" />
            <circle cx="9" cy="11" r="1.2" fill="currentColor" stroke="none" />
            <circle cx="15" cy="11" r="1.2" fill="currentColor" stroke="none" />
            <path d="M9 15h6M3 10H1M23 10h-2M5 21l1.5-2M19 21l-1.5-2" />
          </svg>
        </div>
        <div class="empty-title">智能助手</div>
        <div class="empty-desc">
          你好！我可以帮你完成 <strong>文件读写</strong>、<strong>信息检索</strong>、<strong>数据分析</strong>、<strong>代码编写</strong> 等各类任务。<br />
          请问需要什么帮助？
        </div>
      </div>

      <div v-for="msg in messages" :key="msg.id" class="message" :class="msg.role">
        <!-- 头像 -->
        <div class="message-avatar" :class="msg.role">
          <svg
            v-if="msg.role !== 'user'"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.6"
          >
            <path d="M12 2v3M8 5h8a4 4 0 0 1 4 4v6a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4V9a4 4 0 0 1 4-4Z" />
            <circle cx="9" cy="11" r="1.1" fill="currentColor" stroke="none" />
            <circle cx="15" cy="11" r="1.1" fill="currentColor" stroke="none" />
            <path d="M9 15h6" />
          </svg>
          <el-icon v-else><User /></el-icon>
        </div>

        <div class="message-body">
          <div class="message-meta">
            <span class="message-role">{{ msg.role === 'user' ? '你' : '智能助手' }}</span>
            <span v-if="msg.time" class="message-time">{{ msg.time }}</span>
            <span
              v-if="msg.role !== 'user' && elapsedText(msg)"
              class="message-duration"
              :class="{ live: msg.streaming }"
              :title="msg.streaming ? '正在生成回复，实时统计耗时' : '本轮回复总耗时'"
            >
              <el-icon class="duration-icon"><Timer /></el-icon>
              <span>{{ msg.streaming ? `回复中 ${elapsedText(msg)}` : `耗时 ${elapsedText(msg)}` }}</span>
              <span v-if="msg.streaming" class="live-dot"></span>
            </span>
          </div>

          <div class="message-bubble" :class="{ streaming: msg.streaming }">
            <template v-for="(block, i) in msg.content_blocks" :key="i">
              <!-- 思考过程：卡片式，默认展开、可折叠 -->
              <div
                v-if="isReasoningBlock(block)"
                class="thinking-card"
                :class="{ active: msg.streaming, expanded: isReasoningOpen(msg) }"
              >
                <div class="thinking-header" @click="toggleReasoning(msg)">
                  <div class="thinking-header-left">
                    <div class="thinking-icon-wrap" :class="msg.streaming ? 'running' : 'completed'">
                      <el-icon v-if="msg.streaming" class="thinking-spin"><Loading /></el-icon>
                      <el-icon v-else><Check /></el-icon>
                    </div>
                    <span class="thinking-title">思考过程</span>
                    <span class="thinking-summary">
                      {{ msg.streaming ? '正在分析问题…' : `已分析 ${reasoningText(block).length} 字` }}
                    </span>
                  </div>
                  <div class="thinking-header-right">
                    <span class="thinking-status-badge" :class="msg.streaming ? 'running' : 'completed'">
                      {{ msg.streaming ? '分析中' : '已完成' }}
                    </span>
                    <el-icon class="thinking-toggle" :class="{ rotated: isReasoningOpen(msg) }">
                      <ArrowDown />
                    </el-icon>
                  </div>
                </div>
                <div v-show="isReasoningOpen(msg)" class="thinking-content">
                  <div class="reasoning-text">{{ reasoningText(block) }}</div>
                </div>
              </div>

              <!-- 助手提问卡片：缺少文件名等必要信息时弹出输入框，等待用户回答 -->
              <div v-else-if="isAskBlock(block)" class="ask-card" :class="askStatus(block)">
                <div class="ask-head">
                  <span class="ask-icon"><el-icon><EditPen /></el-icon></span>
                  <span class="ask-title">{{ block.title || '需要你补充信息' }}</span>
                  <span class="ask-status" :class="askStatus(block)">
                    {{
                      askStatus(block) === 'pending'
                        ? '待回答'
                        : askStatus(block) === 'timeout'
                          ? '已超时'
                          : askStatus(block) === 'skipped'
                            ? '已跳过'
                            : '已回答'
                    }}
                  </span>
                </div>

                <div class="ask-question">{{ block.question }}</div>

                <div v-if="block.status === 'pending'" class="ask-body">
                  <span class="ask-waiting">等待你在弹窗中回答…</span>
                  <el-button size="small" type="primary" plain @click="emit('ask', block)">
                    打开回答框
                  </el-button>
                </div>

                <div v-else-if="block.status === 'answered'" class="ask-answer">
                  你的回答：<strong>{{ block.answer }}</strong>
                </div>
              </div>

              <!-- Chat 模式写任务：由智能体判断后建议切换 Agent 模式 -->
              <div v-else-if="isModeSuggestionBlock(block)" class="mode-suggest-card">
                <div class="mode-suggest-head">
                  <span class="mode-suggest-icon"><el-icon><Switch /></el-icon></span>
                  <span class="mode-suggest-title">建议切换到 Agent 模式</span>
                  <span v-if="block.category" class="mode-suggest-tag">{{ block.category }}</span>
                  <span class="mode-suggest-status" :class="block.status">
                    {{
                      block.status === 'pending'
                        ? '待选择'
                        : block.status === 'switched'
                          ? '已切换到 Agent'
                          : '继续 Chat 回答'
                    }}
                  </span>
                </div>
                <div class="mode-suggest-reason">{{ block.reason || '该任务需要写入文件或执行命令' }}</div>
                <div v-if="(block.status ?? 'pending') === 'pending'" class="mode-suggest-actions">
                  <el-button
                    size="small"
                    type="primary"
                    @click="emit('mode-suggestion', block, 'switch')"
                  >
                    切换到 Agent 模式
                  </el-button>
                  <el-button size="small" plain @click="emit('mode-suggestion', block, 'chat')">
                    继续用 Chat
                  </el-button>
                </div>
              </div>

              <!-- 联网搜索来源：真实网页结果，标题可点击跳转 -->
              <div
                v-else-if="isWebSourcesBlock(block) && showWebSources !== false"
                class="web-sources"
              >
                <div class="web-sources-head">
                  <el-icon><Search /></el-icon>
                  <span>联网搜索来源</span>
                  <span v-if="block.provider" class="web-sources-engine">{{ block.provider }}</span>
                  <span class="web-sources-count">{{ webSourceItems(block).length }} 条</span>
                </div>
                <div class="web-sources-list">
                  <a
                    v-for="(item, idx) in webSourceItems(block)"
                    :key="`${idx}-${item.url}`"
                    class="web-source-item"
                    :href="item.url"
                    target="_blank"
                    rel="noopener noreferrer"
                    :title="item.snippet"
                  >
                    <span class="web-source-index">{{ idx + 1 }}</span>
                    <span class="web-source-body">
                      <span class="web-source-title">{{ item.title || item.url }}</span>
                      <span v-if="item.snippet" class="web-source-snippet">{{ item.snippet }}</span>
                      <span class="web-source-meta">
                        {{ item.source }}
                        <template v-if="item.published_at"> · {{ String(item.published_at).slice(0, 10) }}</template>
                      </span>
                    </span>
                  </a>
                </div>
              </div>

              <!-- 连续工具调用：同一段内合并为一个分组，减少重复卡片 -->
              <template v-else-if="isToolBlock(block)">
                <ToolCallGroup
                  v-if="isToolGroupStart(msg, i)"
                  :entries="toolGroupEntries(msg, i)"
                />
              </template>

              <!-- 错误提示：模型调用失败等，常驻展示、不折叠、不随刷新消失 -->
              <div v-else-if="isErrorBlock(block)" class="block-error">
                <div class="block-error-head">
                  <el-icon class="block-error-icon"><WarningFilled /></el-icon>
                  <span class="block-error-title">{{ blockText(block) || '模型调用失败' }}</span>
                </div>
                <div v-if="block.detail" class="block-error-detail">{{ block.detail }}</div>
                <div v-if="block.hint" class="block-error-hint">{{ block.hint }}</div>
              </div>

              <!-- 正文：助手按 Markdown 渲染，用户保持原文换行 -->
              <div
                v-else-if="isTextBlock(block)"
                class="block-text"
                :class="{ 'markdown-body': msg.role !== 'user' }"
                v-html="renderBlock(block, msg.role, msg.streaming)"
                @click="onContentClick($event, msg)"
              ></div>

              <!-- 知识库来源数据块：仅用于来源标记的预览数据，不直接展示 -->
              <span v-else-if="isKbSourcesBlock(block)" hidden></span>

              <!-- 图片 -->
              <el-image
                v-else-if="isImageBlock(block)"
                class="block-image"
                :src="blockUrl(block)"
                :preview-src-list="[blockUrl(block)]"
                fit="contain"
                hide-on-click-modal
              />

              <!-- 附件：点击打开在线预览（PDF / Word / Markdown / Excel 等） -->
              <button
                v-else-if="isFileBlock(block)"
                type="button"
                class="block-file"
                :title="`预览 ${blockName(block)}`"
                @click="openAttachmentPreview(block)"
              >
                <el-icon><Document /></el-icon>
                <span>{{ blockName(block) }}</span>
                <span class="block-file-hint">预览</span>
              </button>
            </template>

            <!-- 打字指示器 -->
            <div v-if="msg.streaming && !hasText(msg) && !hasPendingAsk(msg)" class="typing-indicator">
              <span></span><span></span><span></span>
            </div>
          </div>

          <!-- 回复底部操作：token 用量 + 一键复制完整回复 -->
          <div
            v-if="msg.role !== 'user' && !msg.streaming && (copyText(msg) || msg.totalTokens != null)"
            class="message-actions"
          >
            <span
              v-if="msg.totalTokens != null"
              class="msg-token-usage"
              :title="`输入 ${msg.promptTokens ?? 0} / 输出 ${msg.completionTokens ?? 0} / 共 ${msg.totalTokens} tokens`"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7">
                <path d="M12 3 3 12l9 9 9-9-9-9Z" />
                <path d="M12 8v8" />
              </svg>
              <template v-if="msg.promptTokens != null || msg.completionTokens != null">
                输入 {{ formatTokens(msg.promptTokens ?? 0) }} · 输出
                {{ formatTokens(msg.completionTokens ?? 0) }} · 共
                {{ formatTokens(msg.totalTokens ?? 0) }} tokens
              </template>
              <template v-else> 共消耗 {{ formatTokens(msg.totalTokens ?? 0) }} tokens </template>
            </span>
            <el-tooltip
              :content="copiedId === msg.id ? '已复制' : '复制'"
              placement="top"
              :show-after="150"
            >
              <button
                type="button"
                class="msg-action-btn"
                :class="{ copied: copiedId === msg.id }"
                aria-label="复制回复内容"
                @click="copyMessage(msg)"
              >
                <el-icon v-if="copiedId === msg.id"><Check /></el-icon>
                <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
                  <rect x="9" y="9" width="11" height="11" rx="2" />
                  <path d="M5 15V5a2 2 0 0 1 2-2h10" />
                </svg>
              </button>
            </el-tooltip>
          </div>
        </div>
      </div>
    </div>
  </el-scrollbar>

  <!-- 文档在线预览：Word / Excel 在弹窗内直接查看，并可一键下载 -->
  <DocPreviewDialog
    v-model="previewVisible"
    :source="previewSource"
    :session-id="previewSessionId"
    :path="previewPath"
    :filename="previewName"
    :doc-id="previewDocId"
  />

  <!-- 知识库来源预览：点击正文里的知识库标记，查看命中的文档片段 -->
  <el-dialog
    v-model="kbPreview.visible"
    class="kb-preview-dialog"
    width="min(880px, 92vw)"
    top="7vh"
    destroy-on-close
  >
    <template #header>
      <div class="kb-preview-head">
        <span class="kb-preview-icon">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7">
            <path d="M4 19.5V5a2 2 0 0 1 2-2h9l5 5v11.5a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19.5Z" />
            <path d="M8 8h5M8 12h8M8 16h6" />
          </svg>
        </span>
        <div class="kb-preview-title">
          <span class="kb-preview-name">{{ kbPreview.source || '知识库文档' }}</span>
          <span class="kb-preview-sub">
            知识库：<em>{{ kbPreview.dataset || '未命名知识库' }}</em>
            <template v-if="kbPreview.chunks.length"> · 命中 {{ kbPreview.chunks.length }} 个片段</template>
          </span>
        </div>
      </div>
    </template>

    <div class="kb-preview-body">
      <el-alert
        v-if="kbPreview.fallback"
        class="kb-fallback-tip"
        title="该文档未保留原始文件（历史入库文档），暂以命中片段展示；重新上传后可按原格式预览"
        type="info"
        :closable="false"
        show-icon
      />
      <template v-if="kbPreview.chunks.length">
        <div v-for="(chunk, i) in kbPreview.chunks" :key="i" class="kb-preview-chunk">
          <div class="kb-preview-chunk-head">
            <span class="kb-preview-chunk-index">片段 {{ i + 1 }}</span>
            <span v-if="chunk.score != null" class="kb-preview-chunk-score">
              相似度 {{ chunk.score.toFixed(3) }}
            </span>
          </div>
          <pre class="kb-preview-chunk-text">{{ chunk.content }}</pre>
        </div>
      </template>
      <el-empty
        v-else
        description="该轮回答未缓存可预览的知识库片段，请重新提问后再试"
        :image-size="88"
      />
    </div>

    <template #footer>
      <div class="kb-preview-footer">
        <el-button @click="kbPreview.visible = false">关闭</el-button>
      </div>
    </template>
  </el-dialog>

  <!-- 代码块运行对话框：先预览代码，确认后真实执行并展示结果 -->
  <el-dialog
    v-model="runDialog.visible"
    class="code-run-dialog"
    width="720px"
    top="7vh"
    align-center
    :close-on-click-modal="!runDialog.running"
    :close-on-press-escape="!runDialog.running"
    :show-close="!runDialog.running"
    destroy-on-close
  >
    <template #header>
      <div class="code-run-dialog__head">
        <div class="head-main">
          <span class="head-icon">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M8 5v14l11-7z" fill="currentColor" />
            </svg>
          </span>
          <div class="head-text">
            <div class="head-title">运行代码</div>
            <div class="head-sub">在会话工作区中真实执行</div>
          </div>
        </div>
        <span class="lang-pill">{{ runLanguageLabel }}</span>
      </div>
    </template>

    <div class="code-run-dialog__body">
      <div class="code-panel">
        <div class="code-panel__bar">
          <span class="bar-dots"><i></i><i></i><i></i></span>
          <span class="bar-file">{{ runLanguageLabel }} 代码</span>
          <span class="bar-lines">{{ runLineCount }} 行</span>
        </div>
        <pre class="code-panel__code"><code>{{ runDialog.code }}</code></pre>
      </div>

      <div v-if="runDialog.running" class="run-state running">
        <el-icon class="is-loading"><Loading /></el-icon>
        <span>正在会话工作区执行…</span>
      </div>

      <div v-else-if="runDialog.error" class="run-state failed">
        <div class="run-state__head">
          <span class="status-dot" />
          <span class="status-text">运行失败</span>
        </div>
        <pre class="run-state__output">{{ runDialog.error }}</pre>
      </div>

      <div
        v-else-if="runDialog.result"
        class="run-state"
        :class="runDialog.result.ok ? 'ok' : runDialog.result.timed_out ? 'timeout' : 'failed'"
      >
        <div class="run-state__head">
          <span class="status-dot" />
          <span class="status-text">{{ runStatusText }}</span>
          <span class="stat">退出码 {{ runDialog.result.exit_code ?? '-' }}</span>
          <span class="stat">{{ runDialog.result.duration_ms }} ms</span>
          <span class="stat command">{{ runDialog.result.command }}</span>
        </div>
        <pre v-if="runDialog.result.stdout" class="run-state__output">{{ runDialog.result.stdout }}</pre>
        <pre v-if="runDialog.result.stderr" class="run-state__output stderr">{{ runDialog.result.stderr }}</pre>
        <div v-if="!runDialog.result.stdout && !runDialog.result.stderr" class="run-state__empty">
          （无输出）
        </div>
      </div>

      <div v-else class="run-hint">
        <span class="run-hint__icon">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z" fill="currentColor" /></svg>
        </span>
        <span>确认代码后点击「运行」，将在当前会话的工作区中执行</span>
      </div>
    </div>

    <template #footer>
      <div class="code-run-dialog__footer">
        <span class="footer-note">默认超时 15 秒 · 代码仅在当前会话工作区执行</span>
        <div class="footer-actions">
          <button
            type="button"
            class="run-ghost-btn"
            :disabled="runDialog.running"
            @click="runDialog.visible = false"
          >
            关闭
          </button>
          <button
            type="button"
            class="run-submit-btn"
            :disabled="runDialog.running"
            @click="confirmRun"
          >
            <el-icon v-if="runDialog.running" class="is-loading"><Loading /></el-icon>
            <svg v-else viewBox="0 0 24 24" aria-hidden="true">
              <path d="M8 5v14l11-7z" fill="currentColor" />
            </svg>
            <span>{{ runDialog.running ? '运行中…' : runDialog.result ? '重新运行' : '运行' }}</span>
          </button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, onUnmounted, reactive, ref, watch } from 'vue'
import MarkdownIt from 'markdown-it'
import { ElMessage } from 'element-plus'
import { ArrowDown, Check, Document, EditPen, Loading, Search, Switch, Timer, User, WarningFilled } from '@element-plus/icons-vue'
import { runCode, type RunCodeResult } from '@/api/chat'
import { attachmentUrl } from '@/api/workspace'
import { previewKbDocument, resolveKbDocument } from '@/api/ownKb'
import type { ContentBlock } from '@/types'
import DocPreviewDialog from './DocPreviewDialog.vue'
import ToolCallGroup from './ToolCallGroup.vue'

// html: false 关闭内联 HTML，避免模型输出注入脚本；breaks 让单换行也成行
const md = new MarkdownIt({ html: false, linkify: true, breaks: true, typographer: false })

// 表格外包一层可横向滚动的容器：table 本身保持 display:table 才能正常排版
md.renderer.rules.table_open = () => '<div class="table-wrap"><table>\n'
md.renderer.rules.table_close = () => '</table></div>\n'

// ---- 代码块「运行」按钮（仅编程模式） ----
// 支持的语言与后端 code_runner 的白名单保持一致
const RUNNABLE_LANGUAGES = new Set([
  'python',
  'python3',
  'py',
  'javascript',
  'js',
  'node',
  'mjs',
  'bash',
  'sh',
  'shell',
  'zsh',
  'powershell',
  'pwsh',
  'ps1',
  'cmd',
  'bat',
  'batch'
])

// 自定义 fence 渲染：保留默认代码块外观，额外加语言标签与运行按钮。
// 代码原文以 base64 放入 data-code，避免引号/HTML 转义与事件绑定问题。
// 流式输出中的代码块可能不完整，暂不展示运行按钮，避免执行半截代码。
let renderingStreaming = false

md.renderer.rules.fence = (tokens: any, idx: number) => {
  const token = tokens[idx]
  const info = String(token.info || '').trim().split(/\s+/)[0] ?? ''
  const lang = info.toLowerCase().replace(/^\./, '')
  const code = String(token.content || '')
  const escapedLang = escapeHtml(lang || 'code')
  const runnable =
    !!props.codingMode && !renderingStreaming && !!props.sessionId && RUNNABLE_LANGUAGES.has(lang)
  const runBtn = runnable
    ? `<button type="button" class="code-run-btn" data-lang="${escapedLang}" ` +
      `data-code="${toBase64(code)}" title="在会话工作区运行这段代码">` +
      `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>` +
      `<span>运行</span></button>`
    : ''
  const langTag = props.codingMode ? `<span class="code-lang">${escapedLang}</span>` : ''
  const cls = lang ? ` class="language-${escapedLang}"` : ''
  return `<pre>${langTag}${runBtn}<code${cls}>${escapeHtml(code)}</code></pre>\n`
}

/** Unicode 安全的 base64 编码：代码里可能含中文注释 */
function toBase64(text: string): string {
  const bytes = new TextEncoder().encode(text)
  let binary = ''
  const chunk = 0x8000
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk))
  }
  return btoa(binary)
}

function fromBase64(encoded: string): string {
  try {
    const binary = atob(encoded)
    const bytes = Uint8Array.from(binary, (ch) => ch.charCodeAt(0))
    return new TextDecoder().decode(bytes)
  } catch {
    return ''
  }
}

// 工作区文件下载链接整体渲染为统一的文档卡片：
// 图标 + 文件名 + 类型，右侧「预览」，点击文件名区域下载（带令牌 fetch，避免 401）。
const DOC_HREF_RE = /\/api\/workspace\/sessions\/([^/?#]+)\/download\?path=([^&#]+)$/

function safeDecode(value: string): string {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}

function docMeta(path: string): { kind: string; badge: string; label: string } {
  const ext = (path.split('.').pop() ?? '').toLowerCase()
  if (ext === 'docx') return { kind: 'word', badge: 'W', label: 'Word 文档' }
  if (ext === 'xlsx' || ext === 'xlsm' || ext === 'xls') {
    return { kind: 'excel', badge: 'X', label: 'Excel 表格' }
  }
  if (ext === 'pptx' || ext === 'ppt') {
    return { kind: 'ppt', badge: 'P', label: 'PPT 演示文稿' }
  }
  if (ext === 'pdf') return { kind: 'pdf', badge: 'PDF', label: 'PDF 文档' }
  return { kind: 'file', badge: 'F', label: '文件' }
}

md.core.ruler.push('workspace_doc_card', (state: any) => {
  for (const token of state.tokens) {
    if (token.type !== 'inline' || !token.children) continue
    const children = token.children
    for (let i = 0; i < children.length; i++) {
      const open = children[i]
      if (open.type !== 'link_open') continue
      const href: string = open.attrGet('href') ?? ''
      const match = DOC_HREF_RE.exec(href)
      if (!match) continue
      let depth = 0
      let close = -1
      for (let j = i; j < children.length; j++) {
        if (children[j].type === 'link_open') depth += 1
        else if (children[j].type === 'link_close' && --depth === 0) {
          close = j
          break
        }
      }
      if (close < 0) continue
      const sessionId = match[1]
      const path = safeDecode(match[2])
      const name = path.split('/').pop() || path
      const meta = docMeta(path)
      const card = new state.Token('html_inline', '', 0)
      card.content =
        `<span class="doc-file-card ${meta.kind}">` +
        `<span class="doc-file-icon">${meta.badge}</span>` +
        `<a class="doc-file-main" href="${escapeHtml(href)}" data-doc-download="1" ` +
        `data-session-id="${escapeHtml(sessionId)}" data-file-path="${escapeHtml(path)}">` +
        `<span class="doc-file-name">${escapeHtml(name)}</span>` +
        `<span class="doc-file-type">${meta.label} · 点击下载</span></a>` +
        `<button type="button" class="doc-preview-btn" data-session-id="${escapeHtml(sessionId)}" ` +
        `data-file-path="${escapeHtml(path)}" data-file-name="${escapeHtml(name)}">预览</button>` +
        `</span>`
      children.splice(i, close - i + 1, card)
      i += 1
    }
  }
})

// ---- 知识库来源标记：把回答里的【知识库：X｜文档：Y】渲染成小号彩色标签 ----
// 标签只展示知识库名（小字、独立配色）与文档名，点击打开片段预览弹窗。
const KB_CITE_RE = /【知识库[:：]\s*([^｜|】]+?)\s*[｜|]\s*文档[:：]\s*([^】]+?)】/g

function kbChipHtml(dataset: string, source: string): string {
  const ds = escapeHtml(dataset)
  const src = escapeHtml(source)
  return (
    `<button type="button" class="kb-cite-chip" data-kb-dataset="${ds}" data-kb-source="${src}" ` +
    `title="点击预览知识库「${ds}」文档「${src}」">` +
    `<svg viewBox="0 0 24 24" aria-hidden="true">` +
    `<path d="M4 19.5V5a2 2 0 0 1 2-2h9l5 5v11.5a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19.5Z"/>` +
    `<path d="M8 8h5M8 12h8M8 16h6"/></svg>` +
    `<span class="kb-cite-name">${ds}</span>` +
    `<span class="kb-cite-doc">${src}</span>` +
    `</button>`
  )
}

md.core.ruler.push('kb_citation_chip', (state: any) => {
  for (const token of state.tokens) {
    if (token.type !== 'inline' || !token.children) continue
    const out: any[] = []
    for (const child of token.children) {
      if (child.type !== 'text' || !child.content.includes('【知识库')) {
        out.push(child)
        continue
      }
      const content = child.content as string
      let last = 0
      KB_CITE_RE.lastIndex = 0
      let match: RegExpExecArray | null
      while ((match = KB_CITE_RE.exec(content))) {
        if (match.index > last) {
          const text = new state.Token('text', '', 0)
          text.content = content.slice(last, match.index)
          out.push(text)
        }
        const chip = new state.Token('html_inline', '', 0)
        chip.content = kbChipHtml(match[1].trim(), match[2].trim())
        out.push(chip)
        last = match.index + match[0].length
      }
      if (last < content.length) {
        const text = new state.Token('text', '', 0)
        text.content = content.slice(last)
        out.push(text)
      }
    }
    token.children = out
  }
})

// 点击正文里的工作区下载链接：接口要求 Bearer，浏览器直接打开会 401，
// 统一走 fetch → blob → a[download] 触发浏览器保存。
async function onContentClick(
  event: MouseEvent,
  msg?: { content_blocks: ContentBlock[] }
) {
  const target = event.target as HTMLElement

  const runBtn = target.closest('button.code-run-btn') as HTMLButtonElement | null
  if (runBtn) {
    event.preventDefault()
    openRunDialog(runBtn)
    return
  }

  const kbChip = target.closest('button.kb-cite-chip') as HTMLButtonElement | null
  if (kbChip) {
    event.preventDefault()
    openKbPreview(msg, kbChip.dataset.kbDataset ?? '', kbChip.dataset.kbSource ?? '')
    return
  }

  const previewBtn = target.closest('button.doc-preview-btn') as HTMLButtonElement | null
  if (previewBtn) {
    event.preventDefault()
    previewSource.value = 'workspace'
    previewSessionId.value = previewBtn.dataset.sessionId ?? ''
    previewPath.value = previewBtn.dataset.filePath ?? ''
    previewName.value = previewBtn.dataset.fileName ?? ''
    previewVisible.value = true
    return
  }

  const anchor = target.closest('a[data-doc-download]') as HTMLAnchorElement | null
  if (!anchor) return
  event.preventDefault()
  await downloadFromHref(anchor.getAttribute('href') ?? '', '')
}

async function downloadFromHref(href: string, fallbackName: string) {
  const token = localStorage.getItem('aiops_token')
  try {
    const resp = await fetch(href, {
      headers: token ? { Authorization: `Bearer ${token}` } : {}
    })
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
    // 文件名优先取响应头 Content-Disposition，兜底用调用方给的名称或 URL 的 path 参数
    const cd = resp.headers.get('Content-Disposition') ?? ''
    const cdMatch = /filename\*?=(?:UTF-8'')?["']?([^"';]+)/i.exec(cd)
    let filename = cdMatch ? decodeURIComponent(cdMatch[1]) : ''
    if (!filename) filename = fallbackName
    if (!filename) {
      try {
        filename = decodeURIComponent(
          new URL(href, location.origin).searchParams.get('path')?.split('/').pop() ?? ''
        )
      } catch {
        filename = ''
      }
    }
    if (!filename) filename = 'download'
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    URL.revokeObjectURL(url)
  } catch {
    ElMessage.error('文件下载失败，请稍后重试')
  }
}

// ---- 代码块运行：点击按钮弹出运行对话框，确认后在会话工作区真实执行 ----
const LANGUAGE_LABELS: Record<string, string> = {
  python: 'Python',
  python3: 'Python',
  py: 'Python',
  javascript: 'JavaScript',
  js: 'JavaScript',
  node: 'JavaScript',
  mjs: 'JavaScript',
  bash: 'Bash',
  sh: 'Bash',
  shell: 'Bash',
  zsh: 'Bash',
  powershell: 'PowerShell',
  pwsh: 'PowerShell',
  ps1: 'PowerShell',
  cmd: 'CMD',
  bat: 'CMD',
  batch: 'CMD'
}

const runDialog = reactive({
  visible: false,
  language: '',
  code: '',
  running: false,
  result: null as RunCodeResult | null,
  error: ''
})

const runLanguageLabel = computed(
  () => LANGUAGE_LABELS[runDialog.language] ?? (runDialog.language || '代码')
)
const runLineCount = computed(() =>
  runDialog.code ? runDialog.code.replace(/\n$/, '').split('\n').length : 0
)
const runStatusText = computed(() => {
  const res = runDialog.result
  if (!res) return ''
  return res.timed_out ? '运行超时' : res.ok ? '运行成功' : '运行失败'
})

function openRunDialog(btn: HTMLButtonElement) {
  if (!props.sessionId) {
    ElMessage.warning('请先选择会话')
    return
  }
  const code = fromBase64(btn.dataset.code ?? '')
  if (!code.trim()) {
    ElMessage.warning('代码内容为空，无法运行')
    return
  }
  runDialog.language = btn.dataset.lang ?? ''
  runDialog.code = code
  runDialog.result = null
  runDialog.error = ''
  runDialog.running = false
  runDialog.visible = true
}

async function confirmRun() {
  if (runDialog.running) return
  if (!props.sessionId) {
    ElMessage.warning('请先选择会话')
    return
  }
  runDialog.running = true
  runDialog.result = null
  runDialog.error = ''
  try {
    const res = (await runCode(props.sessionId, {
      language: runDialog.language,
      code: runDialog.code
    })).data
    runDialog.result = res
  } catch (err) {
    runDialog.error = runErrorText(err)
  } finally {
    runDialog.running = false
  }
}

function runErrorText(err: unknown): string {
  const e = err as {
    response?: { data?: { detail?: unknown } }
    message?: string
  }
  const detail = e?.response?.data?.detail
  if (typeof detail === 'string' && detail) return detail
  if (detail) return JSON.stringify(detail)
  return e?.message ?? '未知错误'
}

// ---- 文档预览弹窗状态（预览按钮由 Markdown 规则注入） ----
const previewVisible = ref(false)
const previewSessionId = ref('')
const previewPath = ref('')
const previewName = ref('')
// workspace：模型生成的产物；attachment：用户上传的附件；kb：知识库文档原文
const previewSource = ref<'workspace' | 'attachment' | 'kb'>('workspace')
// source=kb 时的知识库文档 id
const previewDocId = ref('')

// ---- 知识库来源预览弹窗：数据来自助手消息里的 kb_sources 块 ----
const kbPreview = reactive({
  visible: false,
  dataset: '',
  source: '',
  // 原文未保留（历史入库文档）时退回展示命中片段
  fallback: false,
  chunks: [] as { content: string; score: number | null }[]
})

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

// 模型经常漏写表格分隔行（| --- | --- |），导致 Markdown 把表格当纯文本渲染。
// 渲染前检测「表头行 + 数据行」相邻且缺少分隔行的场景，自动补齐。
function ensureTableSeparator(text: string): string {
  if (!text.includes('|')) return text
  const rowRe = /^\s*\|.*\|\s*$/
  const sepRe = /^\s*\|?[\s:|-]*-[\s:|-]*\|?\s*$/
  const cellCount = (line: string) => {
    let s = line.trim()
    if (s.startsWith('|')) s = s.slice(1)
    if (s.endsWith('|')) s = s.slice(0, -1)
    return s.split('|').length
  }
  const lines = text.split('\n')
  const out: string[] = []
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    const next = lines[i + 1]
    const prev = i > 0 ? lines[i - 1] : ''
    out.push(line)
    // 只在「表头行」后补一次：前一行不是表格行（当前是表格第一行）+
    // 当前行是普通数据行（非分隔行）+ 下一行也是普通数据行。
    // 若不加前一行限制，每个数据行后面都会被误补一行分隔，渲染成隔行出现 ---。
    const prevIsTableRow = prev ? rowRe.test(prev) : false
    if (
      next &&
      !prevIsTableRow &&
      rowRe.test(line) &&
      !sepRe.test(line) &&
      rowRe.test(next) &&
      !sepRe.test(next)
    ) {
      const cols = Math.max(1, cellCount(line))
      out.push('| ' + Array(cols).fill('---').join(' | ') + ' |')
    }
  }
  return out.join('\n')
}

function renderBlock(block: ContentBlock, role: string, streaming = false): string {
  const text = role === 'user' ? blockText(block) : stripToolMarkup(blockText(block))
  // 用户输入按纯文本展示，保留换行
  if (role === 'user') return escapeHtml(text)
  renderingStreaming = streaming
  try {
    return md.render(ensureTableSeparator(text))
  } finally {
    renderingStreaming = false
  }
}

// 部分推理服务未开启 tool parser，会把工具调用写成 <tool_call> 文本输出。
// 后端已做解析与剥离，这里再做一层兜底，保证任何残留标记都不会显示给用户。
const TOOL_MARKUP_RES: RegExp[] = [
  /<tool_call>[\s\S]*?<\/tool_call>/g,
  /<function=[^>]*>[\s\S]*?<\/function>/g,
  /<parameter=[^>]*>[\s\S]*?<\/parameter>/g,
  /<\/?tool_call>/g,
  /<\/?function=[^>]*>/g,
  /<\/?parameter=[^>]*>/g
]

function stripToolMarkup(text: string): string {
  if (!text) return ''
  let out = text
  for (const re of TOOL_MARKUP_RES) out = out.replace(re, '')
  return out.replace(/\n{3,}/g, '\n\n').trim()
}

function reasoningText(b: ContentBlock): string {
  return stripToolMarkup(blockText(b))
}

// 本地消息结构：在后端消息基础上补充流式渲染状态
export interface DisplayMessage {
  id: string
  role: string
  content_blocks: ContentBlock[]
  streaming?: boolean
  /** 消息时间，仅用于展示 */
  time?: string
  /** 助手回复耗时（毫秒）：已完成消息由后端返回 */
  elapsedMs?: number
  /** 流式回复的本地起始时间戳，用于实时计时 */
  startedAt?: number
  /** 本轮累计消耗的 token 总数，用于展示「共消耗」 */
  totalTokens?: number
  /** 本轮累计输入 token（prompt_tokens） */
  promptTokens?: number
  /** 本轮累计输出 token（completion_tokens） */
  completionTokens?: number
}

const props = withDefaults(
  defineProps<{
    messages: DisplayMessage[]
    /** 当前会话 ID：代码块运行需要归属校验 */
    sessionId?: string
    /** 是否编程模式：仅该模式展示代码块「运行」按钮 */
    codingMode?: boolean
    /** 是否展示联网搜索来源卡片（关闭后整块不渲染） */
    showWebSources?: boolean
  }>(),
  // 布尔 prop 缺省时 Vue 会转为 false，这里显式默认展示来源卡片
  { sessionId: '', codingMode: false, showWebSources: true }
)

// 流式期间每秒刷新「当前时间」，驱动回复耗时实时跳动
const now = ref(Date.now())
let elapsedTimer: number | undefined

function syncElapsedTimer() {
  const streaming = props.messages.some((m) => m.streaming && m.startedAt)
  if (streaming && elapsedTimer === undefined) {
    now.value = Date.now()
    elapsedTimer = window.setInterval(() => {
      now.value = Date.now()
    }, 1000)
  } else if (!streaming && elapsedTimer !== undefined) {
    window.clearInterval(elapsedTimer)
    elapsedTimer = undefined
  }
}

watch(() => props.messages.some((m) => m.streaming && !!m.startedAt), syncElapsedTimer, { immediate: true })

onUnmounted(() => {
  if (elapsedTimer !== undefined) window.clearInterval(elapsedTimer)
})

/** 回复耗时文本：流式时按本地起始时间实时计算，结束后用后端耗时 */
function elapsedText(msg: DisplayMessage): string {
  const ms = msg.streaming && msg.startedAt ? now.value - msg.startedAt : msg.elapsedMs
  if (ms === undefined || ms === null || ms < 0) return ''
  if (ms < 1000) return `${Math.max(0.1, Math.round(ms / 100) / 10)}s`
  const seconds = ms / 1000
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const minutes = Math.floor(seconds / 60)
  const rest = Math.round(seconds % 60)
  return rest ? `${minutes}m ${rest}s` : `${minutes}m`
}

/** token 数格式化：超过 1k 用 k/M 缩写，避免长数字撑开操作行 */
function formatTokens(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`
  if (value >= 1000) return `${(value / 1000).toFixed(2)}k`
  return String(value)
}

const emit = defineEmits<{
  /** 用户在提问卡片上点击「打开回答框」，由父组件弹出交互对话框 */
  (e: 'ask', block: ContentBlock): void
  /** 用户选择切换 Agent 或继续用 Chat，由父组件原地重跑同一问题 */
  (e: 'mode-suggestion', block: ContentBlock, action: 'switch' | 'chat'): void
}>()

// ---- 回复一键复制 ----
const copiedId = ref('')
let copiedTimer: number | undefined

/** 汇总回复正文（排除思考过程、提问卡片与工具结果） */
function copyText(msg: DisplayMessage): string {
  return msg.content_blocks
    .filter((block) => isTextBlock(block) && !isReasoningBlock(block) && !isAskBlock(block))
    .map((block) => blockText(block).trim())
    .filter(Boolean)
    .join('\n\n')
}

async function copyMessage(msg: DisplayMessage) {
  const text = copyText(msg)
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    // 非安全上下文（内网 IP + http）下降级为 textarea 复制
    const textarea = document.createElement('textarea')
    textarea.value = text
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.select()
    document.execCommand('copy')
    document.body.removeChild(textarea)
  }
  copiedId.value = msg.id
  ElMessage.success('已复制到剪贴板')
  if (copiedTimer !== undefined) window.clearTimeout(copiedTimer)
  copiedTimer = window.setTimeout(() => {
    copiedId.value = ''
  }, 2000)
}

onUnmounted(() => {
  if (copiedTimer !== undefined) window.clearTimeout(copiedTimer)
})

const scrollbarRef = ref()

// 是否自动滚动到底部：用户手动向上滚动时暂停，滚回底部附近时恢复
const autoScrollEnabled = ref(true)
// 距离底部多少像素以内视为"在底部附近"
const AUTO_SCROLL_THRESHOLD = 120

function handleScroll() {
  const el = scrollbarRef.value?.wrapRef
  if (!el) return
  const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
  autoScrollEnabled.value = distanceFromBottom <= AUTO_SCROLL_THRESHOLD
}

// 用户主动向上滚动时立即暂停自动跟随，避免流式输出把正在看的历史内容拉回底部
function handleWheel(event: WheelEvent) {
  if (event.deltaY < 0) autoScrollEnabled.value = false
}

// 推理面板默认展开：生成中实时展示推理，完成后也保留全文，用户可手动收起
const reasoningExpanded = reactive<Record<string, boolean>>({})

function isReasoningOpen(msg: DisplayMessage): boolean {
  const state = reasoningExpanded[msg.id]
  return state === undefined ? true : state
}

function toggleReasoning(msg: DisplayMessage) {
  reasoningExpanded[msg.id] = !isReasoningOpen(msg)
}

// 新内容（正文或推理）到达时，仅当用户在底部附近才自动滚动
watch(
  () =>
    props.messages
      .map((m) => {
        const textLength = m.content_blocks.reduce((n, b) => n + (blockText(b)?.length || 0), 0)
        // 工具卡片新增/状态变化会改变块数量，需要一起触发跟随滚动
        return `${textLength}:${m.content_blocks.length}:${m.streaming ? 1 : 0}`
      })
      .join(','),
  async () => {
    if (!autoScrollEnabled.value) return
    await nextTick()
    scrollToBottom()
  },
  { deep: true }
)

// 用户自己发出新消息时，即使正在回看历史也回到最新一条
watch(
  () => props.messages.length,
  async (next, prev) => {
    if (next <= prev) return
    if (props.messages[next - 1]?.role !== 'user') return
    autoScrollEnabled.value = true
    await nextTick()
    scrollToBottom()
  }
)

function scrollToBottom() {
  const el = scrollbarRef.value?.wrapRef
  if (el) el.scrollTop = el.scrollHeight
}

// ---- 内容块类型的宽松判断（后端结构可能演进，尽量兼容） ----
function isReasoningBlock(b: ContentBlock) {
  const t = (b.type ?? '').toLowerCase()
  return t.includes('reasoning') || t.includes('thinking')
}

function isToolBlock(b: ContentBlock) {
  return (b.type ?? '').toLowerCase() === 'tool_call'
}

// 知识库来源数据块：不直接展示，供正文里的来源标记点击预览
function isKbSourcesBlock(b: ContentBlock) {
  return (b.type ?? '').toLowerCase() === 'kb_sources'
}

// 联网搜索来源块：展示搜索引擎返回的真实网页（标题 / 摘要 / 链接）
function isWebSourcesBlock(b: ContentBlock) {
  return (b.type ?? '').toLowerCase() === 'web_sources'
}

function webSourceItems(b: ContentBlock): Array<Record<string, any>> {
  const items = (b as any).items
  return Array.isArray(items) ? items : []
}

// ---- 提问卡片（agent 缺少必要信息时等待用户输入） ----
function isAskBlock(b: ContentBlock) {
  return (b.type ?? '').toLowerCase() === 'ask'
}

// ---- Chat 模式写任务建议卡片 ----
function isModeSuggestionBlock(b: ContentBlock) {
  return (b.type ?? '').toLowerCase() === 'mode_suggestion'
}

function askStatus(b: ContentBlock): string {
  return String(b.status ?? 'pending')
}

function hasPendingAsk(msg: DisplayMessage) {
  return msg.content_blocks.some((b) => isAskBlock(b) && askStatus(b) === 'pending')
}

function isTextBlock(b: ContentBlock) {
  const t = (b.type ?? '').toLowerCase()
  return !t || t.includes('text') || t.includes('delta')
}

// ---- 错误卡片（模型调用失败等，常驻展示） ----
function isErrorBlock(b: ContentBlock) {
  return (b.type ?? '').toLowerCase() === 'error'
}

function isImageBlock(b: ContentBlock) {
  const t = (b.type ?? '').toLowerCase()
  return t.includes('image') || t.includes('img')
}

// 仅真正的文件块渲染「附件 预览」；未知/空块不再兜底成附件按钮
function isFileBlock(b: ContentBlock) {
  const t = (b.type ?? '').toLowerCase()
  return t === 'file' && Boolean(b.name ?? b.filename ?? b.file_name ?? b.path ?? b.url)
}

// ---- 连续工具调用分组：同一段内相邻 tool_call 合并展示 ----
function isToolGroupStart(msg: DisplayMessage, index: number) {
  if (!isToolBlock(msg.content_blocks[index])) return false
  return index === 0 || !isToolBlock(msg.content_blocks[index - 1])
}

function toolGroupEntries(msg: DisplayMessage, index: number) {
  const entries: { block: ContentBlock; index: number; key: string }[] = []
  for (let i = index; i < msg.content_blocks.length; i += 1) {
    const block = msg.content_blocks[i]
    if (!isToolBlock(block)) break
    entries.push({ block, index: i, key: `${msg.id}:${i}` })
  }
  return entries
}

function blockText(b: ContentBlock) {
  return b.text ?? b.content ?? b.delta ?? ''
}

function blockUrl(b: ContentBlock) {
  // 图片地址可能是 url / path(后端附件相对路径，经 /api/files 提供) / data(base64)
  if (b.url) return b.url
  if (b.path) return attachmentUrl(b.path)
  if (b.data) return `data:${b.mimeType ?? b.mime_type ?? 'image/png'};base64,${b.data}`
  return ''
}

function blockName(b: ContentBlock) {
  return b.name ?? b.filename ?? b.file_name ?? '附件'
}

/** 点击用户上传的附件：打开在线预览弹窗（path 形如 <session_id>/<存储文件名>） */
function openAttachmentPreview(block: ContentBlock) {
  const path = block.path ?? ''
  if (!path) {
    ElMessage.warning('该附件缺少文件路径，无法预览')
    return
  }
  previewSource.value = 'attachment'
  previewSessionId.value = path.split('/')[0] ?? ''
  previewPath.value = path
  previewName.value = blockName(block)
  previewVisible.value = true
}

/** 点击正文里的知识库来源标记：优先按原格式预览原文（PDF/Word），无原文时退回展示命中片段 */
async function openKbPreview(
  msg: { content_blocks: ContentBlock[] } | undefined,
  dataset: string,
  source: string
) {
  const block = msg?.content_blocks?.find((b) => isKbSourcesBlock(b))
  const items = Array.isArray(block?.items) ? block.items : []
  const matched =
    items.find(
      (x: any) => String(x?.dataset ?? '') === dataset && String(x?.source ?? '') === source
    ) ??
    items.find((x: any) => String(x?.source ?? '') === source) ??
    items.find((x: any) => String(x?.dataset ?? '') === dataset)
  const docName = source || String(matched?.source ?? '')
  // doc_id 随 kb_sources 落库；历史消息没有时按知识库名 + 文档名反查
  let docId = String(matched?.doc_id ?? '')
  if (!docId && docName) {
    try {
      docId = (await resolveKbDocument(dataset || String(matched?.dataset ?? ''), docName)).data
        .doc_id
    } catch {
      docId = ''
    }
  }
  if (docId) {
    const kind = await previewKbKind(docId)
    if (kind) {
      // 原文可用：复用文档预览弹窗按原格式渲染（PDF 内嵌 / Word 转 HTML）
      previewSource.value = 'kb'
      previewDocId.value = docId
      previewSessionId.value = ''
      previewPath.value = ''
      previewName.value = docName
      previewVisible.value = true
      return
    }
  }
  // 无原文（历史入库文档 / 解析失败）：退回展示命中片段
  kbPreview.dataset = dataset || String(matched?.dataset ?? '')
  kbPreview.source = docName
  kbPreview.fallback = Boolean(docId)
  kbPreview.chunks = (Array.isArray(matched?.chunks) ? matched.chunks : []).map((c: any) => ({
    content: String(c?.content ?? ''),
    score: typeof c?.score === 'number' ? c.score : null
  }))
  kbPreview.visible = true
}

/** 知识库文档能否按原格式预览：能则返回预览 kind，否则返回空（404/解析失败/不支持） */
async function previewKbKind(docId: string): Promise<string> {
  try {
    const res = await previewKbDocument(docId)
    return res.data.kind === 'unsupported' ? '' : res.data.kind
  } catch {
    return ''
  }
}

function hasText(msg: DisplayMessage) {
  // 仅当存在非空正文（不含推理块）时隐藏"思考中"提示
  return msg.content_blocks.some((b) => isTextBlock(b) && !isReasoningBlock(b) && blockText(b))
}
</script>

<style scoped lang="scss">
.message-scroll {
  flex: 1;
  min-height: 0;
}

.message-list {
  display: flex;
  flex-direction: column;
  gap: 20px;
  width: 100%;
  max-width: 1320px;
  min-height: 100%;
  /* 左右留白对称收窄，助手与工具卡片获得更完整的可用宽度 */
  padding: 24px 12px 28px;
  margin: 0 auto;
  box-sizing: border-box;
}

/* ---------- 空状态 ---------- */
.empty-state {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 48px 24px;
  min-height: 360px;

  .empty-icon-wrap {
    position: relative;
    margin-bottom: 20px;

    .empty-icon-glow {
      position: absolute;
      inset: -20px;
      background: radial-gradient(circle, rgb(14 165 233 / 22%) 0%, transparent 70%);
      border-radius: 50%;
      animation: empty-glow 3s ease-in-out infinite;
    }

    .empty-bot-icon {
      position: relative;
      width: 76px;
      height: 76px;
      color: #0284c7;
    }
  }

  .empty-title {
    margin-bottom: 10px;
    font-size: 20px;
    font-weight: 600;
    color: #0f172a;
    letter-spacing: 0.3px;
  }

  .empty-desc {
    max-width: 460px;
    font-size: 13.5px;
    line-height: 1.9;
    color: #64748b;
    text-align: center;

    strong {
      color: #0284c7;
      font-weight: 500;
    }
  }
}

@keyframes empty-glow {
  0%,
  100% {
    opacity: 0.55;
    transform: scale(0.96);
  }

  50% {
    opacity: 1;
    transform: scale(1.06);
  }
}

/* ---------- 消息 ---------- */
.message {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  animation: message-in 0.28s ease-out;

  &.user {
    flex-direction: row-reverse;

    .message-meta {
      justify-content: flex-end;
    }

    .message-bubble {
      // 用户消息用中性浅灰底，不使用蓝色底纹
      background: #f4f5f7;
      color: #1e293b;
      border: 1px solid #e6e8ec;
      border-radius: 18px 18px 4px 18px;
      box-shadow: none;
    }

    .message-avatar {
      background: linear-gradient(135deg, #64748b 0%, #334155 100%);
      box-shadow:
        0 0 0 2px #fff,
        0 4px 12px rgb(51 65 85 / 25%);
    }
  }

  &.assistant,
  &.system {
    // 助手回复贴合页面底色，不再包一层卡片边框，避免每次回复都出现外框
    .message-bubble {
      padding: 2px 0 0;
      background: transparent;
      color: #1e293b;
      border: none;
      border-radius: 0;
      box-shadow: none;

      &.streaming {
        border: none;
        box-shadow: none;
      }
    }

    .message-avatar {
      background: linear-gradient(135deg, #0ea5e9 0%, #0284c7 100%);
      box-shadow:
        0 0 0 2px #fff,
        0 4px 14px rgb(14 165 233 / 30%);
    }
  }
}

@keyframes message-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.message-avatar {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: #fff;

  svg {
    width: 20px;
    height: 20px;
  }

  .el-icon {
    font-size: 18px;
  }
}

.message-body {
  max-width: 78%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

// 助手回复承载表格/代码/工具卡片，给更宽的展示空间
.message.assistant .message-body,
.message.system .message-body {
  max-width: 94%;
}

@media (max-width: 768px) {
  .message-list {
    gap: 16px;
    padding: 18px 10px 22px;
  }

  .message-body {
    max-width: 86%;
  }

  .message.assistant .message-body,
  .message.system .message-body {
    max-width: 96%;
  }

  .message-avatar {
    width: 30px;
    height: 30px;
    border-radius: 8px;
  }
}

.message-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 2px;

  .message-role {
    font-size: 12px;
    font-weight: 600;
    color: #475569;
  }

  .message-time {
    font-size: 11px;
    color: #94a3b8;
  }

  /* 助手回复耗时：流式实时计时 + 结束后总耗时 */
  .message-duration {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    line-height: 1.5;
    color: #0369a1;
    background: linear-gradient(135deg, rgb(14 165 233 / 12%) 0%, rgb(79 70 229 / 10%) 100%);
    border: 1px solid rgb(14 165 233 / 22%);
    border-radius: 999px;
    white-space: nowrap;
    transition: color 0.2s ease, border-color 0.2s ease;
    font-variant-numeric: tabular-nums;

    &.live {
      color: #0284c7;
      border-color: rgb(14 165 233 / 40%);
      box-shadow: 0 0 0 3px rgb(14 165 233 / 8%);
    }

    .duration-icon {
      font-size: 12px;
    }

    .live-dot {
      width: 5px;
      height: 5px;
      border-radius: 50%;
      background: #0ea5e9;
      animation: duration-pulse 1.1s ease-in-out infinite;
    }
  }
}

@keyframes duration-pulse {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.8);
  }

  50% {
    opacity: 1;
    transform: scale(1);
  }
}

.message-bubble {
  padding: 18px 22px;
  font-size: 14.5px;
  line-height: 1.8;
  word-break: break-word;
  white-space: normal;
  min-width: 0;

  &.streaming {
    border-style: solid;
  }

  .block-image {
    max-width: 280px;
    max-height: 220px;
    border-radius: 8px;
    display: block;
    margin: 4px 0;
  }

  .block-file {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 10px;
    margin: 4px 0;
    font-family: inherit;
    font-size: 13px;
    color: inherit;
    cursor: pointer;
    background: #f1f5f9;
    border: 1px solid rgb(148 163 184 / 20%);
    border-radius: 8px;
    transition: background-color 0.18s, border-color 0.18s, transform 0.18s;

    &:hover {
      background: #e8eef7;
      border-color: rgb(99 102 241 / 45%);
      transform: translateY(-1px);
    }

    .block-file-hint {
      padding-left: 4px;
      font-size: 11px;
      color: #94a3b8;
    }

    &:hover .block-file-hint {
      color: #6366f1;
    }
  }
}

/* ---------- 思考过程卡片 ---------- */
.thinking-card {
  display: flex;
  flex-direction: column;
  margin-bottom: 6px;
  border: 1px solid rgb(14 165 233 / 16%);
  border-radius: 9px;
  background: linear-gradient(135deg, rgb(240 249 255 / 90%) 0%, rgb(245 243 255 / 80%) 100%);
  overflow: hidden;
  transition: border-color 0.2s, max-height 0.25s ease, box-shadow 0.2s;
  max-height: 38px; /* 折叠态：仅 header 高度 */

  &.expanded {
    max-height: 600px; /* 展开态：足够容纳推理全文 */
  }

  &.active {
    border-color: rgb(14 165 233 / 34%);
  }

  .thinking-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    height: 30px;
    padding: 0 9px;
    cursor: pointer;
    user-select: none;
  }

  .thinking-header-left {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }

  .thinking-icon-wrap {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 16px;
    height: 16px;
    border-radius: 4px;
    font-size: 11px;

    &.running {
      color: #0284c7;
      background: rgb(14 165 233 / 12%);
    }

    &.completed {
      color: #16a34a;
      background: rgb(22 163 74 / 12%);
    }
  }

  .thinking-spin {
    animation: thinking-spin 1s linear infinite;
  }

  .thinking-title {
    font-size: 12px;
    font-weight: 600;
    color: #0f172a;
    white-space: nowrap;
  }

  .thinking-summary {
    overflow: hidden;
    font-size: 11px;
    color: #94a3b8;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .thinking-header-right {
    display: flex;
    align-items: center;
    gap: 6px;
    flex-shrink: 0;
  }

  .thinking-status-badge {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 1px 7px;
    font-size: 10px;
    line-height: 1.5;
    border-radius: 999px;

    &.running {
      color: #0369a1;
      background: rgb(14 165 233 / 12%);

      &::before {
        width: 4px;
        height: 4px;
        content: '';
        background: currentcolor;
        border-radius: 50%;
        animation: pulse-dot 1.2s ease-in-out infinite;
      }
    }

    &.completed {
      color: #15803d;
      background: rgb(22 163 74 / 12%);
    }
  }

  .thinking-toggle {
    font-size: 11px;
    color: #94a3b8;
    transition: transform 0.2s;

    &.rotated {
      transform: rotate(180deg);
    }
  }

  .thinking-content {
    padding: 0 10px 8px;
  }

  .reasoning-text {
    max-height: 156px;
    overflow-y: auto;
    padding: 2px 0 2px 8px;
    font-size: 11.5px;
    line-height: 1.65;
    color: #64748b;
    white-space: pre-wrap;
    border-left: 2px solid rgb(14 165 233 / 22%);
    scrollbar-width: thin;
  }
}

@keyframes thinking-spin {
  to {
    transform: rotate(360deg);
  }
}

@keyframes pulse-dot {
  0%,
  100% {
    opacity: 0.35;
  }

  50% {
    opacity: 1;
  }
}

/* ---------- 提问卡片（等待用户输入） ---------- */
.ask-card {
  margin-bottom: 10px;
  padding: 12px 14px;
  border: 1px solid rgb(93 135 255 / 28%);
  border-radius: 12px;
  background: linear-gradient(180deg, #f8faff 0%, #f2f6ff 100%);

  &.answered,
  &.skipped,
  &.timeout {
    border-color: rgb(148 163 184 / 26%);
    background: linear-gradient(180deg, #fbfdff 0%, #f8fafc 100%);
  }

  .ask-head {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .ask-icon {
    display: flex;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    font-size: 11px;
    color: #fff;
    background: linear-gradient(135deg, #5d87ff 0%, #7c5cff 100%);
    border-radius: 6px;
  }

  .ask-title {
    flex: 1;
    overflow: hidden;
    font-size: 13px;
    font-weight: 600;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .ask-status {
    padding: 1px 8px;
    font-size: 11px;
    border-radius: 999px;

    &.pending {
      color: #1d4ed8;
      background: rgb(93 135 255 / 14%);
    }

    &.answered {
      color: #15803d;
      background: rgb(22 163 74 / 12%);
    }

    &.skipped,
    &.timeout {
      color: #64748b;
      background: rgb(148 163 184 / 16%);
    }
  }

  .ask-question {
    margin: 9px 0 10px;
    font-size: 13.5px;
    line-height: 1.65;
    color: var(--app-text-1);
  }

  .ask-body {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .ask-waiting {
    font-size: 12.5px;
    color: var(--app-text-3);
  }

  .ask-answer {
    font-size: 13px;
    color: var(--app-text-2);

    strong {
      color: var(--app-text-1);
    }
  }
}

/* ---------- Chat 模式写任务：建议切换 Agent 模式 ---------- */
.mode-suggest-card {
  padding: 12px 14px;
  margin-bottom: 10px;
  border: 1px solid rgb(245 158 11 / 32%);
  border-radius: 12px;
  background: linear-gradient(180deg, #fffbeb 0%, #fefce8 100%);

  .mode-suggest-head {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .mode-suggest-icon {
    display: flex;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    width: 20px;
    height: 20px;
    font-size: 11px;
    color: #fff;
    background: linear-gradient(135deg, #f59e0b 0%, #f97316 100%);
    border-radius: 6px;
  }

  .mode-suggest-title {
    font-size: 13px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  .mode-suggest-tag {
    padding: 1px 8px;
    font-size: 11px;
    color: #b45309;
    background: rgb(245 158 11 / 14%);
    border-radius: 999px;
  }

  .mode-suggest-status {
    margin-left: auto;
    padding: 1px 8px;
    font-size: 11px;
    color: #b45309;
    background: rgb(245 158 11 / 14%);
    border-radius: 999px;

    &.switched {
      color: #15803d;
      background: rgb(22 163 74 / 12%);
    }

    &.chat {
      color: #64748b;
      background: rgb(148 163 184 / 16%);
    }
  }

  .mode-suggest-reason {
    margin: 9px 0 10px;
    font-size: 13px;
    line-height: 1.65;
    color: var(--app-text-2);
  }

  .mode-suggest-actions {
    display: flex;
    gap: 8px;
  }
}

/* 模型调用失败：常驻错误卡片 */
.block-error {
  padding: 12px 14px;
  margin-bottom: 10px;
  border: 1px solid rgb(248 113 113 / 32%);
  border-radius: 12px;
  background: linear-gradient(180deg, #fef2f2 0%, #fff7f7 100%);

  .block-error-head {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .block-error-icon {
    font-size: 15px;
    color: #dc2626;
  }

  .block-error-title {
    font-size: 13px;
    font-weight: 600;
    color: #b91c1c;
  }

  .block-error-detail {
    margin-top: 8px;
    font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
    font-size: 12px;
    line-height: 1.65;
    color: #7f1d1d;
    word-break: break-word;
    white-space: pre-wrap;
  }

  .block-error-hint {
    margin-top: 8px;
    padding-top: 8px;
    font-size: 12px;
    line-height: 1.6;
    color: #9a3412;
    border-top: 1px dashed rgb(248 113 113 / 30%);
  }
}

.tool-call-item {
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
    border-color: rgb(57 120 246 / 26%);
    box-shadow: 0 3px 14px rgb(57 120 246 / 7%);
  }

  &.is-error {
    border-color: rgb(240 98 112 / 24%);
  }

  .tool-call-head {
    display: flex;
    align-items: center;
    gap: 9px;
    min-height: 44px;
    padding: 8px 12px;
    cursor: pointer;
    user-select: none;
    outline: none;

    &:focus-visible {
      box-shadow: inset 0 0 0 2px rgb(57 120 246 / 40%);
    }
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
  }

  &.is-error .tool-call-icon {
    background: linear-gradient(145deg, #f58a94 0%, #e05a69 100%);
    box-shadow: 0 2px 6px rgb(224 90 105 / 22%);
  }

  .tool-spin {
    animation: tool-spin 1s linear infinite;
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
    padding: 2px 12px 11px;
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
    max-height: 240px;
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

  .tool-code-empty {
    padding: 8px 10px;
    font-size: 11px;
    color: #aab4c4;
    background: #f9fbfe;
    border: 1px dashed #e7edf8;
    border-radius: 8px;
  }
}

@keyframes tool-spin {
  to {
    transform: rotate(360deg);
  }
}

/* ---------- 回复底部操作：token 用量 + 一键复制 ---------- */
.message-actions {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-top: 5px;
  padding-left: 2px;
}

.msg-token-usage {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: 12px;
  line-height: 1;
  color: #94a3b8;
  white-space: nowrap;

  svg {
    width: 13px;
    height: 13px;
    color: #a5b4fc;
  }
}

.msg-action-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  color: #64748b;
  cursor: pointer;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 8px;
  transition: color 0.16s ease, background 0.16s ease, border-color 0.16s ease;

  svg {
    width: 15px;
    height: 15px;
  }

  .el-icon {
    font-size: 15px;
  }

  &:hover {
    color: #4f46e5;
    background: rgb(99 102 241 / 8%);
    border-color: rgb(99 102 241 / 18%);
  }

  &.copied {
    color: #10b981;
    background: rgb(16 185 129 / 10%);
    border-color: rgb(16 185 129 / 24%);
  }
}

/* ---------- 打字指示器 ---------- */
.typing-indicator {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 2px;

  span {
    width: 6px;
    height: 6px;
    background: #0ea5e9;
    border-radius: 50%;
    animation: typing-bounce 1.2s infinite ease-in-out;

    &:nth-child(2) {
      animation-delay: 0.15s;
    }

    &:nth-child(3) {
      animation-delay: 0.3s;
    }
  }
}

@keyframes typing-bounce {
  0%,
  60%,
  100% {
    opacity: 0.35;
    transform: translateY(0);
  }

  30% {
    opacity: 1;
    transform: translateY(-4px);
  }
}

/* ---------- Markdown 正文 ---------- */
/* v-html 插入的节点不带 scoped 属性，必须用 :deep 让样式作用到渲染内容 */
:deep(.markdown-body) {
  > :first-child {
    margin-top: 0;
  }

  > :last-child {
    margin-bottom: 0;
  }

  // 知识库来源标记：小号彩色标签，点击弹出文档片段预览
  button.kb-cite-chip {
    display: inline-flex;
    gap: 4px;
    align-items: center;
    padding: 1px 8px;
    margin: 0 2px;
    font-size: 11px;
    line-height: 18px;
    vertical-align: baseline;
    cursor: pointer;
    background: linear-gradient(135deg, rgb(14 116 144 / 9%), rgb(8 145 178 / 14%));
    border: 1px solid rgb(14 116 144 / 24%);
    border-radius: 999px;
    transition: all 0.16s ease;

    svg {
      width: 11px;
      height: 11px;
      color: #0e7490;
      fill: none;
      stroke: currentcolor;
      stroke-width: 1.8;
      stroke-linecap: round;
      stroke-linejoin: round;
    }

    .kb-cite-name {
      font-weight: 600;
      color: #0e7490;
    }

    .kb-cite-doc {
      max-width: 220px;
      overflow: hidden;
      font-size: 10.5px;
      color: #64748b;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    &:hover {
      color: #fff;
      background: linear-gradient(135deg, #0891b2, #0e7490);
      border-color: transparent;
      box-shadow: 0 3px 10px rgb(8 145 178 / 26%);

      svg,
      .kb-cite-name,
      .kb-cite-doc {
        color: #fff;
      }
    }
  }

  p {
    margin: 0 0 12px;
  }

  // 工作区文档卡片：图标 + 文件名 + 类型 + 预览/下载，合成单一卡片避免拼接错乱
  .doc-file-card {
    display: inline-flex;
    gap: 9px;
    align-items: center;
    max-width: 100%;
    padding: 5px 6px 5px 10px;
    margin: 4px 6px 4px 0;
    vertical-align: middle;
    background: linear-gradient(135deg, #fff, #f8faff);
    border: 1px solid rgb(148 163 184 / 22%);
    border-radius: 12px;
    box-shadow: 0 1px 3px rgb(15 23 42 / 5%);
    transition: border-color 0.18s ease, box-shadow 0.18s ease;

    &:hover {
      border-color: rgb(99 102 241 / 35%);
      box-shadow: 0 4px 14px rgb(99 102 241 / 10%);
    }
  }

  .doc-file-icon {
    display: inline-flex;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    font-size: 12px;
    font-weight: 700;
    color: #fff;
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    border-radius: 7px;
  }

  .doc-file-card.excel .doc-file-icon {
    background: linear-gradient(135deg, #10b981, #059669);
  }

  .doc-file-card.ppt .doc-file-icon {
    background: linear-gradient(135deg, #f97316, #ea580c);
  }

  .doc-file-card.pdf .doc-file-icon {
    font-size: 9px;
    letter-spacing: 0.02em;
    background: linear-gradient(135deg, #f87171, #dc2626);
  }

  .doc-file-card.file .doc-file-icon {
    background: linear-gradient(135deg, #94a3b8, #64748b);
  }

  .doc-file-main {
    display: flex;
    flex-direction: column;
    gap: 1px;
    min-width: 0;
    max-width: 260px;
    color: inherit;
    text-decoration: none;
    border-bottom: none;
  }

  .doc-file-name {
    overflow: hidden;
    font-size: 12.5px;
    font-weight: 600;
    color: #1e293b;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .doc-file-type {
    font-size: 10.5px;
    color: #94a3b8;
  }

  .doc-file-main:hover {
    color: inherit;
    text-decoration: none;
    border-bottom-color: transparent;
  }

  .doc-file-main:hover .doc-file-name {
    color: #4f46e5;
  }

  button.doc-preview-btn {
    flex-shrink: 0;
    padding: 5px 11px;
    font-size: 11.5px;
    font-weight: 600;
    color: #4f46e5;
    cursor: pointer;
    background: rgb(99 102 241 / 10%);
    border: 1px solid rgb(99 102 241 / 22%);
    border-radius: 8px;
    transition: all 0.18s ease;

    &:hover {
      color: #fff;
      background: linear-gradient(135deg, #6366f1, #8b5cf6);
      border-color: transparent;
      box-shadow: 0 3px 10px rgb(99 102 241 / 28%);
    }

    &:active {
      transform: translateY(0);
    }
  }

  h1,
  h2,
  h3,
  h4 {
    margin: 20px 0 12px;
    font-weight: 600;
    line-height: 1.45;
    color: #0f172a;
    letter-spacing: 0.2px;
  }

  h1 {
    font-size: 20px;
  }

  h2 {
    padding-bottom: 7px;
    font-size: 17px;
    border-bottom: 1px solid #eef2f7;
  }

  h3 {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 15.5px;

    &::before {
      flex-shrink: 0;
      width: 4px;
      height: 15px;
      content: '';
      background: linear-gradient(180deg, #38bdf8 0%, #6366f1 100%);
      border-radius: 2px;
    }
  }

  h4 {
    font-size: 14.5px;
  }

  ul,
  ol {
    margin: 4px 0 14px;
    padding-left: 24px;
  }

  ul ul,
  ul ol,
  ol ul,
  ol ol {
    margin: 4px 0;
  }

  ul {
    list-style: disc;
  }

  ol {
    list-style: decimal;
  }

  li {
    margin: 6px 0;
    padding-left: 2px;
  }

  li::marker {
    color: #0ea5e9;
    font-weight: 600;
  }

  li > p {
    margin: 0;
  }

  a {
    color: #0284c7;
    text-decoration: none;
    border-bottom: 1px solid rgb(2 132 199 / 25%);
    transition: all 0.15s;

    &:hover {
      color: #0369a1;
      border-bottom-color: #0369a1;
    }
  }

  strong {
    font-weight: 600;
    color: #0c4a6e;
  }

  em {
    color: #475569;
  }

  code {
    padding: 2px 6px;
    font-size: 13px;
    font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
    color: #0369a1;
    background: rgb(14 165 233 / 8%);
    border: 1px solid rgb(14 165 233 / 14%);
    border-radius: 5px;
  }

  pre {
    position: relative;
    margin: 12px 0;
    padding: 38px 16px 14px;
    overflow-x: auto;
    background: linear-gradient(180deg, #111827 0%, #0f172a 100%);
    border-radius: 12px;
    box-shadow: 0 6px 18px rgb(15 23 42 / 16%);

    // macOS 风格窗口圆点
    &::before {
      position: absolute;
      top: 13px;
      left: 15px;
      width: 10px;
      height: 10px;
      content: '';
      background: #f87171;
      border-radius: 50%;
      box-shadow:
        17px 0 0 #fbbf24,
        34px 0 0 #34d399;
    }

    code {
      padding: 0;
      color: #e2e8f0;
      background: transparent;
      border: none;
      font-size: 12.5px;
      line-height: 1.7;
    }

    /* 代码块语言标签 + 运行按钮（仅编程模式渲染按钮） */
    .code-lang {
      position: absolute;
      top: 11px;
      left: 64px;
      font-size: 11px;
      font-weight: 600;
      line-height: 1.5;
      color: #94a3b8;
      letter-spacing: 0.4px;
      text-transform: lowercase;
    }

    .code-run-btn {
      position: absolute;
      top: 7px;
      right: 9px;
      display: inline-flex;
      gap: 4px;
      align-items: center;
      padding: 4px 10px;
      font-family: inherit;
      font-size: 11.5px;
      font-weight: 600;
      line-height: 1.4;
      color: #cbd5e1;
      cursor: pointer;
      background: rgb(148 163 184 / 14%);
      border: 1px solid rgb(148 163 184 / 32%);
      border-radius: 6px;
      transition: color 0.16s ease, background 0.16s ease, border-color 0.16s ease;

      svg {
        width: 10px;
        height: 10px;
        fill: currentcolor;
      }

      &:hover {
        color: #fff;
        background: linear-gradient(135deg, #10b981, #059669);
        border-color: transparent;
      }

      &.running {
        color: #e2e8f0;
        cursor: default;
        opacity: 0.7;
      }
    }
  }

  blockquote {
    margin: 12px 0;
    padding: 10px 16px;
    color: #475569;
    background: linear-gradient(135deg, #f0f9ff 0%, #f5f3ff 100%);
    border-left: 3px solid #38bdf8;
    border-radius: 8px;

    p {
      margin: 0;
    }
  }

  .table-wrap {
    max-width: 100%;
    margin: 16px 0;
    overflow-x: auto;
    background: #fff;
    border: 1px solid #e2eaf5;
    border-radius: 12px;
    box-shadow: 0 4px 16px rgb(15 23 42 / 5%);
  }

  table {
    display: table;
    width: 100%;
    font-size: 13px;
    border-collapse: collapse;
    background: #fff;

    th,
    td {
      padding: 11px 16px;
      text-align: left;
      vertical-align: middle;
      border-bottom: 1px solid #eef2f7;
    }

    th {
      font-size: 12.5px;
      font-weight: 700;
      color: #0b3d91;
      white-space: nowrap;
      letter-spacing: 0.3px;
      background-color: #eef4ff;
      background-image: linear-gradient(135deg, #eef6ff 0%, #eef1ff 100%);
      border-bottom: 1px solid #dbe6f7;
    }

    td {
      color: #334155;
    }

    td:first-child {
      font-weight: 600;
      color: #1e293b;
    }

    tbody tr:last-child td {
      border-bottom: none;
    }

    tbody tr:nth-child(even) td {
      background: #f8fbff;
    }

    tbody tr:hover td {
      background: #eef7ff;
    }
  }

  hr {
    margin: 14px 0;
    border: 0;
    border-top: 1px solid #e2e8f0;
  }

  img {
    max-width: 100%;
    border-radius: 8px;
  }
}

/* 用户气泡保留原始换行，附件/图片配色适配深色底 */
.message.user {
  .block-text {
    white-space: pre-wrap;
  }

  .block-file {
    color: #1e293b;
    background: #fff;
    border-color: #e2e8f0;

    &:hover {
      background: #f8fafc;
      border-color: rgb(99 102 241 / 45%);
    }

    .block-file-hint {
      color: #94a3b8;
    }

    &:hover .block-file-hint {
      color: #6366f1;
    }
  }
}

/* ---- 代码块运行对话框 ---- */
.code-run-dialog__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 22px;
  color: #f8fafc;
  background: linear-gradient(135deg, #0f172a 0%, #1e293b 55%, #065f46 100%);

  .head-main {
    display: flex;
    gap: 12px;
    align-items: center;
  }

  .head-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    color: #34d399;
    background: rgb(16 185 129 / 16%);
    border: 1px solid rgb(52 211 153 / 28%);
    border-radius: 10px;

    svg {
      width: 13px;
      height: 13px;
    }
  }

  .head-title {
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 0.2px;
  }

  .head-sub {
    margin-top: 2px;
    font-size: 11.5px;
    color: #94a3b8;
  }

  .lang-pill {
    padding: 4px 12px;
    font-size: 11.5px;
    font-weight: 600;
    color: #34d399;
    letter-spacing: 0.3px;
    background: rgb(16 185 129 / 12%);
    border: 1px solid rgb(52 211 153 / 30%);
    border-radius: 999px;
  }
}

.code-run-dialog__body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 14px;
  min-height: 0;
  padding: 18px 22px 4px;
  overflow: auto;
}

.code-panel {
  overflow: hidden;
  background: #0b1220;
  border: 1px solid #1e293b;
  border-radius: 12px;

  &__bar {
    display: flex;
    gap: 8px;
    align-items: center;
    padding: 8px 12px;
    background: rgb(148 163 184 / 8%);
    border-bottom: 1px solid rgb(148 163 184 / 12%);

    .bar-dots {
      display: inline-flex;
      gap: 5px;

      i {
        width: 8px;
        height: 8px;
        border-radius: 50%;

        &:nth-child(1) {
          background: #f87171;
        }

        &:nth-child(2) {
          background: #fbbf24;
        }

        &:nth-child(3) {
          background: #34d399;
        }
      }
    }

    .bar-file {
      font-size: 11.5px;
      font-weight: 600;
      color: #cbd5e1;
    }

    .bar-lines {
      margin-left: auto;
      font-size: 11px;
      color: #64748b;
    }
  }

  &__code {
    max-height: 240px;
    padding: 14px 16px;
    margin: 0;
    overflow: auto;
    font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
    font-size: 12.5px;
    line-height: 1.7;
    color: #e2e8f0;
    white-space: pre;
    tab-size: 4;
  }
}

.run-state {
  padding: 12px 14px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 12px;

  &__head {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
    font-size: 12px;
    font-weight: 600;
    color: #475569;
  }

  .status-dot {
    width: 8px;
    height: 8px;
    background: #94a3b8;
    border-radius: 50%;
  }

  .stat {
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 500;
    color: #64748b;
    background: #eef2f7;
    border-radius: 999px;

    &.command {
      font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
    }
  }

  &__output {
    max-height: 200px;
    padding: 10px 12px;
    margin: 8px 0 0;
    overflow: auto;
    font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
    font-size: 11.5px;
    line-height: 1.65;
    color: #e2e8f0;
    word-break: break-word;
    white-space: pre-wrap;
    background: #0b1220;
    border-radius: 8px;

    &.stderr {
      color: #fca5a5;
    }
  }

  &__empty {
    margin-top: 8px;
    font-size: 12px;
    color: #94a3b8;
  }

  &.running {
    display: flex;
    gap: 8px;
    align-items: center;
    font-size: 12.5px;
    color: #0f766e;
    background: #ecfdf5;
    border-color: #a7f3d0;

    .el-icon {
      font-size: 14px;
    }
  }

  &.ok {
    background: #f0fdf4;
    border-color: #bbf7d0;

    .status-dot {
      background: #22c55e;
    }

    .status-text {
      color: #15803d;
    }
  }

  &.failed {
    background: #fef2f2;
    border-color: #fecaca;

    .status-dot {
      background: #ef4444;
    }

    .status-text {
      color: #b91c1c;
    }
  }

  &.timeout {
    background: #fffbeb;
    border-color: #fde68a;

    .status-dot {
      background: #f59e0b;
    }

    .status-text {
      color: #b45309;
    }
  }
}

.run-hint {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
  padding: 16px;
  font-size: 12.5px;
  color: #94a3b8;
  background: #f8fafc;
  border: 1px dashed #e2e8f0;
  border-radius: 12px;

  &__icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 22px;
    color: #10b981;
    background: #ecfdf5;
    border-radius: 50%;

    svg {
      width: 9px;
      height: 9px;
    }
  }
}

.code-run-dialog__footer {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 22px 18px;
  border-top: 1px solid #f1f5f9;

  .footer-note {
    font-size: 11px;
    color: #94a3b8;
  }

  .footer-actions {
    display: flex;
    gap: 10px;
  }
}

.run-ghost-btn {
  padding: 9px 18px;
  font-size: 12.5px;
  color: #475569;
  cursor: pointer;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  transition: all 0.16s ease;

  &:hover {
    color: #0f172a;
    background: #f8fafc;
    border-color: #cbd5e1;
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.6;
  }
}

.run-submit-btn {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 9px 20px;
  font-size: 12.5px;
  font-weight: 600;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(135deg, #10b981, #059669);
  border: none;
  border-radius: 9px;
  box-shadow: 0 6px 16px rgb(16 185 129 / 28%);
  transition: all 0.16s ease;

  svg {
    width: 11px;
    height: 11px;
  }

  &:hover:not(:disabled) {
    filter: brightness(1.05);
    transform: translateY(-1px);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.7;
    box-shadow: none;
    transform: none;
  }
}

/* ---------- 联网搜索来源 ---------- */
.web-sources {
  margin-bottom: 8px;
  padding: 8px 10px;
  border: 1px solid rgb(99 102 241 / 18%);
  border-radius: 9px;
  background: linear-gradient(135deg, rgb(238 242 255 / 75%) 0%, rgb(245 243 255 / 60%) 100%);
}

.web-sources-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
  color: #4338ca;

  .el-icon {
    font-size: 13px;
  }
}

.web-sources-engine {
  padding: 0 6px;
  border-radius: 999px;
  background: rgb(99 102 241 / 12%);
  font-size: 11px;
  font-weight: 500;
  color: #4f46e5;
}

.web-sources-count {
  margin-left: auto;
  font-size: 11px;
  font-weight: 500;
  color: #94a3b8;
}

.web-sources-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.web-source-item {
  display: flex;
  gap: 7px;
  padding: 6px 8px;
  border-radius: 7px;
  background: rgb(255 255 255 / 78%);
  text-decoration: none;
  transition: background-color 0.16s, transform 0.16s;

  &:hover {
    background: #fff;
    transform: translateY(-1px);
  }
}

.web-source-index {
  flex: none;
  width: 16px;
  height: 16px;
  border-radius: 5px;
  background: rgb(99 102 241 / 12%);
  color: #4f46e5;
  font-size: 10px;
  line-height: 16px;
  text-align: center;
}

.web-source-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.web-source-title {
  font-size: 12.5px;
  font-weight: 600;
  color: #1e293b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.web-source-snippet {
  display: -webkit-box;
  overflow: hidden;
  font-size: 11.5px;
  line-height: 1.5;
  color: #64748b;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.web-source-meta {
  font-size: 10.5px;
  color: #94a3b8;
}
</style>

<!-- 弹窗挂载到 body，容器本身需要用非 scoped 样式 -->
<style lang="scss">
.code-run-dialog.el-dialog {
  display: flex;
  flex-direction: column;
  max-height: 90vh;
  overflow: hidden;
  border-radius: 18px;
  box-shadow: 0 28px 70px rgb(15 23 42 / 30%);

  .el-dialog__header {
    padding: 0;
    margin: 0;
  }

  .el-dialog__body {
    padding: 0;
  }

  .el-dialog__footer {
    padding: 0;
  }

  .el-dialog__headerbtn {
    top: 16px;
    right: 14px;

    .el-dialog__close {
      color: #94a3b8;

      &:hover {
        color: #e2e8f0;
      }
    }
  }
}

/* ---- 知识库来源预览对话框 ---- */
.kb-preview-dialog.el-dialog {
  display: flex;
  flex-direction: column;
  max-height: 84vh;
  overflow: hidden;
  border-radius: 16px;
  box-shadow: 0 26px 64px rgb(15 23 42 / 24%);

  .el-dialog__header {
    padding: 16px 20px 14px;
    margin: 0;
    border-bottom: 1px solid #eef2f7;
  }

  .el-dialog__body {
    flex: 1;
    padding: 0;
    overflow: auto;
  }

  .el-dialog__footer {
    padding: 12px 20px 16px;
    border-top: 1px solid #f1f5f9;
  }

  .el-dialog__headerbtn {
    top: 14px;
    right: 12px;
  }
}

.kb-preview-head {
  display: flex;
  gap: 11px;
  align-items: center;
  padding-right: 24px;

  .kb-preview-icon {
    display: flex;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    color: #0891b2;
    background: linear-gradient(135deg, rgb(8 145 178 / 12%), rgb(14 116 144 / 8%));
    border: 1px solid rgb(8 145 178 / 18%);
    border-radius: 10px;

    svg {
      width: 18px;
      height: 18px;
      fill: none;
      stroke: currentcolor;
      stroke-linecap: round;
      stroke-linejoin: round;
    }
  }

  .kb-preview-title {
    display: flex;
    flex-direction: column;
    gap: 3px;
    min-width: 0;
  }

  .kb-preview-name {
    overflow: hidden;
    font-size: 15px;
    font-weight: 700;
    color: #0f172a;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .kb-preview-sub {
    font-size: 11.5px;
    color: #94a3b8;

    em {
      font-style: normal;
      font-weight: 600;
      color: #0e7490;
    }
  }
}

.kb-preview-body {
  max-height: 60vh;
  padding: 14px 20px 18px;
  overflow: auto;
  background: #f8fafc;
}

.kb-fallback-tip {
  margin-bottom: 12px;
}

.kb-preview-chunk {
  padding: 12px 14px;
  margin-bottom: 12px;
  background: #fff;
  border: 1px solid #e8eef6;
  border-radius: 11px;
  box-shadow: 0 2px 8px rgb(15 23 42 / 4%);

  &:last-child {
    margin-bottom: 0;
  }

  .kb-preview-chunk-head {
    display: flex;
    gap: 8px;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 8px;
  }

  .kb-preview-chunk-index {
    padding: 1px 8px;
    font-size: 10.5px;
    font-weight: 600;
    color: #0e7490;
    background: rgb(8 145 178 / 10%);
    border-radius: 999px;
  }

  .kb-preview-chunk-score {
    font-size: 10.5px;
    color: #94a3b8;
  }

  .kb-preview-chunk-text {
    margin: 0;
    overflow: visible;
    font-family: inherit;
    font-size: 12.5px;
    line-height: 1.75;
    color: #334155;
    word-break: break-word;
    white-space: pre-wrap;
  }
}
</style>
