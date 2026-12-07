<template>
  <section class="workbench">
    <div class="workbench-main">
      <!-- ---------------------------------------------------- AI 指令控制台 -->
      <div class="copilot-console" :class="{ 'is-open': consoleOpen }">
        <span class="console-aura" aria-hidden="true" />
        <div class="console-head">
          <span class="console-orb"><el-icon><MagicStick /></el-icon></span>
          <div class="console-copy">
            <strong>AI 配置指令</strong>
            <small>用自然语言调整提示词、工作流与能力绑定</small>
          </div>
          <span class="console-live"><i />AI 在线</span>
        </div>

        <div class="console-input">
          <el-input
            v-model="instruction"
            :disabled="submitting"
            placeholder="例如：优化提示词让它更专业 / 补一条异常处理流程 / 语气更简洁"
            @focus="consoleFocused = true"
            @blur="consoleFocused = false"
            @compositionstart="composing = true"
            @compositionend="composing = false"
            @keydown.enter.prevent="onInstructionEnter"
          />
          <button
            type="button"
            class="console-send"
            :disabled="!instruction.trim() || submitting"
            aria-label="提交 AI 指令"
            @click="submitInstruction"
          >
            <el-icon v-if="submitting" class="spin"><Loading /></el-icon>
            <el-icon v-else><Promotion /></el-icon>
          </button>
        </div>

        <transition name="reply-fade">
          <div
            v-if="consoleOpen && (submitting || reply || instructionNotes.length)"
            class="console-reply"
          >
            <div class="reply-line">
              <span class="reply-spark">✦</span>
              <p>
                <template v-if="reply">{{ reply }}</template>
                <span v-if="replyTyping" class="type-cursor" />
                <span v-else-if="!reply && submitting" class="thinking-dots">
                  <i /><i /><i />
                </span>
              </p>
            </div>
            <div v-if="instructionNotes.length" class="reply-notes">
              <span v-for="note in instructionNotes" :key="note">{{ note }}</span>
            </div>
          </div>
        </transition>
      </div>

      <!-- ---------------------------------------------------- 冲突检测 -->
      <transition-group
        v-if="checkingConflicts || hasConflicts"
        name="conflict"
        tag="div"
        class="conflict-rail"
      >
        <div v-if="checkingConflicts && !hasConflicts" key="scanning" class="conflict-scan">
          <span class="scan-bar" />
          正在审查提示词、能力绑定与工作流的一致性…
        </div>
        <article
          v-for="item in conflicts"
          :key="item.id"
          class="conflict-card"
          :class="[`is-${item.severity}`, { 'is-fixing': fixingConflictId === item.id }]"
        >
          <span class="conflict-mark"><el-icon><WarningFilled /></el-icon></span>
          <div class="conflict-copy">
            <div class="conflict-top">
              <strong>{{ item.title }}</strong>
              <span class="conflict-target">{{ item.target_label }}</span>
            </div>
            <p>{{ item.detail }}</p>
            <small v-if="item.suggestion">{{ item.suggestion }}</small>
          </div>
          <button
            type="button"
            class="conflict-fix"
            :disabled="fixingConflictId !== ''"
            @click="fixConflict(item)"
          >
            <el-icon v-if="fixingConflictId === item.id" class="spin"><Loading /></el-icon>
            <span v-else class="fix-spark">✨</span>
            {{ fixingConflictId === item.id ? '智能修复中' : '一键智能修复' }}
          </button>
        </article>
      </transition-group>

      <!-- ---------------------------------------------------- 配置面板 -->
      <div class="studio-card config-card">
        <div class="card-head">
          <div class="preview-title">
            <span class="agent-avatar">{{ iconOf(config.name) }}</span>
            <div>
              <h3>配置预览</h3>
              <p>确认无误后创建，可随时在「Agent 预设」中继续调整</p>
            </div>
          </div>
          <div class="head-tags">
            <span
              class="head-badge"
              :class="{ danger: hasConflicts, scanning: checkingConflicts }"
            >
              <i />{{
                checkingConflicts
                  ? 'AI 校验中'
                  : hasConflicts
                    ? `${conflicts.length} 项待修复`
                    : 'AI 校验通过'
              }}
            </span>
            <el-tag v-if="config.generated_by === 'model'" type="success" effect="light">
              AI 生成
            </el-tag>
            <el-tag v-else type="info" effect="light">规则匹配</el-tag>
          </div>
        </div>

        <div v-if="warnings.length" class="gen-warning">
          <span class="gw-mark">!</span>
          <div>
            <strong>生成提示</strong>
            <p v-for="item in warnings" :key="item">{{ item }}</p>
          </div>
        </div>

        <el-form label-position="top" class="preview-form">
          <el-row :gutter="16">
            <el-col :span="14">
              <el-form-item label="智能体名称" :class="{ 'is-flash': flash('name') }">
                <el-input v-model="config.name" maxlength="20" show-word-limit />
              </el-form-item>
            </el-col>
            <el-col :span="10">
              <el-form-item label="运行模式" :class="{ 'is-flash': flash('mode') }">
                <el-select v-model="config.mode" style="width: 100%">
                  <el-option label="运维 (aiops)" value="aiops" />
                  <el-option label="标准 (standard)" value="standard" />
                  <el-option label="编程 (coding)" value="coding" />
                  <el-option label="创造 (creator)" value="creator" />
                  <el-option label="插件 (plugin)" value="plugin" />
                </el-select>
              </el-form-item>
            </el-col>
          </el-row>
          <el-form-item label="描述" :class="{ 'is-flash': flash('description') }">
            <el-input v-model="config.description" maxlength="120" show-word-limit />
          </el-form-item>
          <el-form-item
            label="系统提示词"
            :class="{
              'is-flash': flash('system_prompt'),
              'is-conflict': isConflict('system_prompt')
            }"
          >
            <el-input v-model="config.system_prompt" type="textarea" :rows="10" />
          </el-form-item>

          <div class="cap-grid">
            <el-form-item
              label="MCP 工具"
              :class="{ 'is-flash': flash('mcp_server_ids') }"
            >
              <el-select
                v-model="config.mcp_server_ids"
                multiple
                clearable
                collapse-tags
                collapse-tags-tooltip
                placeholder="不启用 MCP"
                style="width: 100%"
              >
                <el-option
                  v-for="item in catalog?.mcp || []"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                  :disabled="!item.enabled"
                />
              </el-select>
            </el-form-item>
            <el-form-item
              label="插件"
              :class="{
                'is-flash': flash('plugin_ids'),
                'is-conflict': isConflict('plugin')
              }"
            >
              <el-select
                v-model="config.plugin_ids"
                multiple
                clearable
                collapse-tags
                collapse-tags-tooltip
                placeholder="不启用插件"
                style="width: 100%"
              >
                <el-option
                  v-for="item in catalog?.plugins || []"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                  :disabled="!item.enabled"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="技能" :class="{ 'is-flash': flash('skill_ids') }">
              <el-select
                v-model="config.skill_ids"
                multiple
                clearable
                collapse-tags
                collapse-tags-tooltip
                placeholder="不绑定技能"
                style="width: 100%"
              >
                <el-option
                  v-for="item in catalog?.skills || []"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                  :disabled="!item.enabled"
                />
              </el-select>
            </el-form-item>
            <el-form-item
              label="知识库"
              :class="{
                'is-flash': flash('kb_dataset_id'),
                'is-conflict': isConflict('kb')
              }"
            >
              <el-select
                v-model="config.kb_dataset_id"
                clearable
                placeholder="不绑定知识库"
                style="width: 100%"
                @change="onKbChange"
              >
                <el-option
                  v-for="item in catalog?.datasets || []"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                  :disabled="!item.enabled"
                />
              </el-select>
            </el-form-item>
          </div>

          <div class="switch-row">
            <div
              class="switch-item"
              :class="{ 'is-flash': flash('suggest_enabled'), 'is-conflict': isConflict('suggest') }"
            >
              <div>
                <strong>对话问题推荐</strong>
                <small>在对话输入框上方展示引导问题</small>
              </div>
              <el-switch v-model="config.suggest_enabled" />
            </div>
            <div
              class="switch-item"
              :class="{
                'is-flash': flash('citation_enabled'),
                'is-conflict': isConflict('citation')
              }"
            >
              <div>
                <strong>输出来源引用</strong>
                <small>使用知识库时标注引用来源</small>
              </div>
              <el-switch
                v-model="config.citation_enabled"
                :disabled="!config.kb_dataset_id"
              />
            </div>
          </div>
        </el-form>

        <div
          class="preview-block"
          :class="{
            'is-flash': flash('workflow'),
            'is-conflict': isConflict('workflow')
          }"
        >
          <div class="block-head">
            <h4><el-icon><DataAnalysis /></el-icon> 工作流程</h4>
            <span>{{ (config.workflow || []).length }} 步</span>
          </div>
          <ol v-if="(config.workflow || []).length" class="flow-cards">
            <li v-for="(step, index) in config.workflow" :key="`${index}-${step}`">
              <span class="flow-index">{{ String(index + 1).padStart(2, '0') }}</span>
              <p>{{ step }}</p>
            </li>
          </ol>
          <p v-else class="block-empty">还没有工作流，可在上方指令中让 AI 自动补全。</p>
        </div>

        <div class="preview-block">
          <div class="block-head">
            <h4><el-icon><Connection /></el-icon> 能力匹配</h4>
            <span>{{ (config.tool_plan || []).length }} 项</span>
          </div>
          <div v-if="(config.tool_plan || []).length" class="tool-grid">
            <div
              v-for="tool in config.tool_plan"
              :key="`${tool.type}-${tool.name}`"
              class="tool-card"
            >
              <span class="tool-type" :class="`tool-type--${tool.type}`">
                {{ typeLabel(tool.type) }}
              </span>
              <strong>{{ tool.name }}</strong>
              <small>{{ tool.usage }}</small>
            </div>
          </div>
          <p v-else class="block-empty">
            本次未匹配到额外能力，智能体将基于模型自身知识回答。
          </p>
        </div>

        <div class="preview-actions">
          <el-button @click="emit('back')">重新描述</el-button>
          <el-button type="primary" :loading="creating" @click="emit('create')">
            确认创建智能体
          </el-button>
        </div>
      </div>
    </div>

    <!-- ---------------------------------------------------- 伴生沙箱 -->
    <aside class="sandbox">
      <div class="sandbox-card">
        <div class="sandbox-head">
          <div class="sandbox-title">
            <span class="sandbox-orb">{{ iconOf(config.name) }}</span>
            <div>
              <strong>{{ config.name || '未命名智能体' }}</strong>
              <small>伴生沙箱 · 实时验证</small>
            </div>
          </div>
          <span class="sandbox-live" :class="{ running: sandboxRunning }">
            <i />{{ sandboxRunning ? '推演中' : '已同步' }}
          </span>
        </div>

        <div ref="sandboxBody" class="sandbox-body">
          <p class="sandbox-hint">配置变更后 1.5 秒自动静默测试，结果仅用于预览</p>
          <transition-group name="bubble">
            <div
              v-for="msg in sandboxMessages"
              :key="msg.id"
              class="bubble"
              :class="`bubble--${msg.role}`"
            >
              <p>
                {{ msg.content }}<span v-if="msg.streaming" class="type-cursor" />
              </p>
              <small v-if="msg.meta">{{ msg.meta }}</small>
            </div>
          </transition-group>
          <div v-if="!sandboxMessages.length" class="sandbox-empty">
            <span class="empty-orb"><el-icon><ChatDotRound /></el-icon></span>
            <p>智能体正在准备中…</p>
          </div>
        </div>

        <div class="sandbox-foot">
          <span class="sandbox-meta"><el-icon><Timer /></el-icon>{{ sandboxMeta }}</span>
          <button
            type="button"
            class="sandbox-run"
            :disabled="sandboxRunning"
            @click="runSandbox(true)"
          >
            <el-icon><VideoPlay /></el-icon>{{ sandboxRunning ? '推演中' : '立即测试' }}
          </button>
        </div>
      </div>
    </aside>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  ChatDotRound,
  Connection,
  DataAnalysis,
  Loading,
  MagicStick,
  Promotion,
  Timer,
  VideoPlay,
  WarningFilled
} from '@element-plus/icons-vue'
import type { AgentCatalog, AgentConfig } from '@/api/agents'
import { useAgentCopilot } from '@/composables/agentCopilot'

defineProps<{
  catalog: AgentCatalog | null
  warnings: string[]
  creating: boolean
}>()

const emit = defineEmits<{
  (e: 'back'): void
  (e: 'create'): void
  (e: 'kb-change', value: string | null): void
}>()

// 通过 model 承接配置对象：表单双向绑定不会触发「修改 prop」告警，
// 且与父级共享同一对象引用，AI 补丁落位后可实时同步。
const config = defineModel<AgentConfig>('config', { required: true })
const configRef = computed<AgentConfig | null>(() => config.value)
const active = computed(() => true)

const {
  instruction,
  consoleFocused,
  consoleOpen,
  submitting,
  reply,
  replyTyping,
  instructionNotes,
  flashFields,
  conflicts,
  conflictTargets,
  hasConflicts,
  checkingConflicts,
  fixingConflictId,
  sandboxMessages,
  sandboxRunning,
  sandboxMeta,
  submitInstruction,
  fixConflict,
  runSandbox
} = useAgentCopilot(configRef, active)

const sandboxBody = ref<HTMLElement | null>(null)
const composing = ref(false)

/** 中文输入法选词时按 Enter 不提交，避免打断用户输入 */
function onInstructionEnter() {
  if (composing.value) return
  void submitInstruction()
}

function flash(field: string) {
  return flashFields.value.includes(field)
}

function isConflict(target: string) {
  return conflictTargets.value.has(target)
}

function onKbChange(value: string | null) {
  emit('kb-change', value)
}

function iconOf(name: string) {
  if (/运维|aiops|ops/i.test(name)) return '🛠️'
  if (/客服|问答|知识/i.test(name)) return '💬'
  if (/数据|分析/i.test(name)) return '📊'
  if (/文档|写作|报告/i.test(name)) return '📄'
  return '🤖'
}

function typeLabel(type: string) {
  return { mcp: 'MCP', plugin: '插件', skill: '技能', kb: '知识库' }[type] || type
}

watch(
  () => sandboxMessages.value.map((item) => item.content.length).join(','),
  async () => {
    await nextTick()
    const el = sandboxBody.value
    if (el) el.scrollTop = el.scrollHeight
  }
)
</script>

<style scoped lang="scss">
.workbench {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 356px;
  gap: 18px;
  align-items: start;
}

.workbench-main {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

/* ---------------------------------------------------------------- 指令控制台 */
.copilot-console {
  position: sticky;
  top: 12px;
  z-index: 6;
  padding: 15px 17px;
  overflow: hidden;
  background: linear-gradient(135deg, rgb(255 255 255 / 88%), rgb(246 249 255 / 74%));
  border: 1px solid rgb(99 102 241 / 16%);
  border-radius: 18px;
  box-shadow: 0 14px 34px rgb(59 130 246 / 8%);
  transition:
    border-color 0.3s ease,
    box-shadow 0.3s ease,
    background 0.3s ease,
    backdrop-filter 0.3s ease;

  &.is-open {
    background: rgb(255 255 255 / 62%);
    border-color: rgb(99 102 241 / 38%);
    box-shadow: 0 20px 48px rgb(59 130 246 / 16%);
    backdrop-filter: blur(18px) saturate(140%);
  }
}

.console-aura {
  position: absolute;
  inset: -45% -8%;
  pointer-events: none;
  background:
    radial-gradient(closest-side, rgb(59 130 246 / 24%), transparent 72%) 12% 10% / 52% 92% no-repeat,
    radial-gradient(closest-side, rgb(139 92 246 / 20%), transparent 72%) 88% 92% / 46% 84% no-repeat;
  filter: blur(6px);
  animation: console-breathe 6.5s ease-in-out infinite;
}

@keyframes console-breathe {
  0%,
  100% {
    opacity: 0.55;
    transform: scale(1) translateY(0);
  }
  50% {
    opacity: 0.95;
    transform: scale(1.04) translateY(-2px);
  }
}

.console-head {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 11px;
}

.console-orb {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  font-size: 14px;
  color: #fff;
  background: linear-gradient(135deg, #3b82f6, #8b5cf6);
  border-radius: 10px;
  box-shadow: 0 6px 16px rgb(99 102 241 / 32%);
}

.console-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;

  strong {
    font-size: 13px;
    font-weight: 700;
    color: var(--app-text-1);
    letter-spacing: 0.2px;
  }

  small {
    margin-top: 1px;
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.console-live {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  font-size: 10px;
  font-weight: 600;
  color: #047857;
  background: rgb(16 185 129 / 10%);
  border-radius: 999px;

  i {
    width: 5px;
    height: 5px;
    background: #10b981;
    border-radius: 50%;
    animation: pulse 2s infinite;
  }
}

.console-input {
  position: relative;
  display: flex;
  gap: 8px;

  :deep(.el-input__wrapper) {
    min-height: 42px;
    padding: 0 13px;
    background: rgb(255 255 255 / 82%);
    border-radius: 12px;
    box-shadow: 0 0 0 1px rgb(15 23 42 / 7%) inset;
    transition: box-shadow 0.2s ease;
  }

  :deep(.el-input__wrapper.is-focus) {
    box-shadow:
      0 0 0 1.5px rgb(99 102 241 / 48%) inset,
      0 6px 18px rgb(99 102 241 / 14%);
  }

  :deep(.el-input__inner) {
    font-size: 12.5px;
  }
}

.console-send {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  font-size: 15px;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(135deg, #3b82f6, #7c3aed);
  border: none;
  border-radius: 12px;
  box-shadow: 0 8px 20px rgb(99 102 241 / 30%);
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    opacity 0.18s ease;

  &:hover:not(:disabled) {
    box-shadow: 0 10px 24px rgb(99 102 241 / 40%);
    transform: translateY(-1px);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.4;
    box-shadow: none;
  }
}

.console-reply {
  position: relative;
  padding: 11px 13px;
  margin-top: 11px;
  background: linear-gradient(135deg, rgb(238 242 255 / 78%), rgb(250 245 255 / 66%));
  border: 1px solid rgb(99 102 241 / 14%);
  border-radius: 12px;
}

.reply-line {
  display: flex;
  gap: 8px;

  p {
    margin: 0;
    font-size: 12.5px;
    line-height: 1.7;
    color: var(--app-text-1);
    white-space: pre-wrap;
  }
}

.reply-spark {
  flex-shrink: 0;
  font-size: 12px;
  color: #8b5cf6;
}

.reply-notes {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 9px;
  margin-top: 9px;
  border-top: 1px dashed rgb(99 102 241 / 18%);

  span {
    padding: 3px 8px;
    font-size: 10.5px;
    color: #4338ca;
    background: rgb(255 255 255 / 72%);
    border: 1px solid rgb(99 102 241 / 14%);
    border-radius: 999px;
  }
}

.thinking-dots {
  display: inline-flex;
  gap: 3px;
  margin-left: 4px;

  i {
    width: 5px;
    height: 5px;
    background: #8b5cf6;
    border-radius: 50%;
    animation: dot-bounce 1s infinite;

    &:nth-child(2) {
      animation-delay: 0.15s;
    }

    &:nth-child(3) {
      animation-delay: 0.3s;
    }
  }
}

@keyframes dot-bounce {
  0%,
  80%,
  100% {
    opacity: 0.3;
    transform: translateY(0);
  }
  40% {
    opacity: 1;
    transform: translateY(-3px);
  }
}

.type-cursor {
  display: inline-block;
  width: 2px;
  height: 12px;
  margin-left: 2px;
  vertical-align: -1px;
  background: #6366f1;
  animation: caret 0.9s steps(2, start) infinite;
}

@keyframes caret {
  0%,
  49% {
    opacity: 1;
  }
  50%,
  100% {
    opacity: 0;
  }
}

.reply-fade-enter-active,
.reply-fade-leave-active {
  transition:
    opacity 0.25s ease,
    transform 0.25s ease;
}

.reply-fade-enter-from,
.reply-fade-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

/* ---------------------------------------------------------------- 冲突卡片 */
.conflict-rail {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.conflict-scan {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 11px 14px;
  overflow: hidden;
  font-size: 11.5px;
  color: #64748b;
  background: rgb(248 250 252 / 88%);
  border: 1px dashed rgb(148 163 184 / 38%);
  border-radius: 12px;

  .scan-bar {
    position: relative;
    width: 12px;
    height: 12px;
    border: 2px solid rgb(99 102 241 / 22%);
    border-top-color: #6366f1;
    border-radius: 50%;
    animation: spin 0.9s linear infinite;
  }
}

.conflict-card {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  padding: 14px 15px;
  background: linear-gradient(135deg, rgb(255 251 235 / 96%), rgb(255 247 237 / 88%));
  border: 1px solid rgb(245 158 11 / 26%);
  border-radius: 15px;
  box-shadow:
    0 10px 26px rgb(245 158 11 / 9%),
    0 1px 0 rgb(255 255 255 / 70%) inset;

  &.is-error {
    background: linear-gradient(135deg, rgb(255 247 247 / 97%), rgb(255 241 242 / 90%));
    border-color: rgb(244 63 94 / 26%);
    box-shadow:
      0 10px 26px rgb(244 63 94 / 9%),
      0 1px 0 rgb(255 255 255 / 70%) inset;
  }

  &.is-fixing {
    opacity: 0.72;
    transform: scale(0.995);
  }

  transition:
    opacity 0.3s ease,
    transform 0.3s ease;
}

.conflict-mark {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  font-size: 15px;
  color: #b45309;
  background: rgb(245 158 11 / 14%);
  border-radius: 10px;

  .is-error & {
    color: #be123c;
    background: rgb(244 63 94 / 12%);
  }
}

.conflict-copy {
  flex: 1;
  min-width: 0;

  p {
    margin: 4px 0 0;
    font-size: 11.5px;
    line-height: 1.65;
    color: var(--app-text-2);
  }

  small {
    display: block;
    margin-top: 5px;
    font-size: 11px;
    color: #b45309;
  }

  .is-error & small {
    color: #be123c;
  }
}

.conflict-top {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;

  strong {
    font-size: 12.5px;
    font-weight: 700;
    color: var(--app-text-1);
  }
}

.conflict-target {
  padding: 2px 7px;
  font-size: 10px;
  color: var(--app-text-3);
  background: rgb(15 23 42 / 5%);
  border-radius: 999px;
}

.conflict-fix {
  display: inline-flex;
  flex-shrink: 0;
  gap: 5px;
  align-items: center;
  height: 31px;
  padding: 0 12px;
  font-size: 11px;
  font-weight: 600;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(135deg, #f59e0b, #f43f5e);
  border: none;
  border-radius: 9px;
  box-shadow: 0 7px 18px rgb(244 63 94 / 24%);
  animation: fix-glow 2.6s ease-in-out infinite;
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease,
    opacity 0.18s ease;

  &:hover:not(:disabled) {
    box-shadow: 0 10px 24px rgb(244 63 94 / 34%);
    transform: translateY(-1px);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.55;
    animation: none;
  }

  .fix-spark {
    font-size: 12px;
  }
}

@keyframes fix-glow {
  0%,
  100% {
    box-shadow: 0 7px 18px rgb(244 63 94 / 22%);
  }
  50% {
    box-shadow:
      0 9px 24px rgb(244 63 94 / 36%),
      0 0 0 4px rgb(244 63 94 / 10%);
  }
}

.conflict-enter-active,
.conflict-leave-active,
.conflict-move {
  transition:
    opacity 0.32s ease,
    transform 0.32s ease;
}

.conflict-enter-from,
.conflict-leave-to {
  opacity: 0;
  transform: translateY(-8px) scale(0.985);
}

/* ---------------------------------------------------------------- 配置卡 */
.config-card {
  padding: 20px 22px;
}

.card-head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}

.preview-title {
  display: flex;
  align-items: center;
  gap: 12px;

  h3 {
    margin: 0;
    font-size: 16px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  p {
    margin: 3px 0 0;
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.agent-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  font-size: 20px;
  background: linear-gradient(135deg, rgb(59 130 246 / 16%), rgb(109 94 252 / 16%));
  border: 1px solid rgb(59 130 246 / 18%);
  border-radius: 12px;
}

.head-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.head-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  font-size: 10.5px;
  font-weight: 600;
  color: #047857;
  background: rgb(16 185 129 / 9%);
  border: 1px solid rgb(16 185 129 / 18%);
  border-radius: 999px;

  i {
    width: 5px;
    height: 5px;
    background: #10b981;
    border-radius: 50%;
  }

  &.danger {
    color: #b91c1c;
    background: rgb(244 63 94 / 8%);
    border-color: rgb(244 63 94 / 20%);

    i {
      background: #f43f5e;
      animation: pulse 1.4s infinite;
    }
  }

  &.scanning {
    color: #4338ca;
    background: rgb(99 102 241 / 8%);
    border-color: rgb(99 102 241 / 18%);

    i {
      background: #6366f1;
      animation: pulse 1s infinite;
    }
  }
}

.gen-warning {
  display: flex;
  gap: 10px;
  padding: 11px 13px;
  margin-bottom: 14px;
  background: rgb(255 251 235 / 80%);
  border: 1px solid rgb(245 158 11 / 22%);
  border-radius: 11px;

  .gw-mark {
    display: inline-flex;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    width: 18px;
    height: 18px;
    margin-top: 1px;
    font-size: 11px;
    font-weight: 700;
    color: #fff;
    background: #f59e0b;
    border-radius: 50%;
  }

  strong {
    font-size: 11.5px;
    color: #92400e;
  }

  p {
    margin: 2px 0 0;
    font-size: 11px;
    line-height: 1.6;
    color: #a16207;
  }
}

.preview-form {
  :deep(.el-form-item__label) {
    padding-bottom: 5px;
    font-size: 12px;
    font-weight: 600;
    color: var(--app-text-2);
  }

  :deep(.el-form-item) {
    margin-bottom: 16px;
  }

  :deep(.el-textarea__inner) {
    font-size: 12.5px;
    line-height: 1.75;
  }
}

.cap-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.switch-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.switch-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 11px;
  transition:
    border-color 0.25s ease,
    box-shadow 0.25s ease;

  strong {
    display: block;
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    display: block;
    margin-top: 2px;
    font-size: 11px;
    color: var(--app-text-3);
  }
}

/* 冲突定位：对应表单区域柔和红色描边 */
.preview-form :deep(.el-form-item.is-conflict) {
  .el-textarea__inner,
  .el-input__wrapper,
  .el-select__wrapper {
    box-shadow:
      0 0 0 1px rgb(244 63 94 / 38%) inset,
      0 0 0 4px rgb(244 63 94 / 7%);
  }
}

.switch-item.is-conflict {
  border-color: rgb(244 63 94 / 32%);
  box-shadow: 0 0 0 3px rgb(244 63 94 / 6%);
}

/* AI 补丁落位闪光 */
.preview-form :deep(.el-form-item.is-flash),
.switch-item.is-flash,
.preview-block.is-flash {
  animation: field-flash 1.5s ease;
}

@keyframes field-flash {
  0% {
    box-shadow: 0 0 0 0 rgb(99 102 241 / 0%);
  }
  22% {
    box-shadow: 0 0 0 4px rgb(99 102 241 / 14%);
  }
  100% {
    box-shadow: 0 0 0 0 rgb(99 102 241 / 0%);
  }
}

.preview-block {
  padding: 14px 16px;
  margin-top: 14px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 13px;

  &.is-conflict {
    border-color: rgb(244 63 94 / 26%);
  }
}

.block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;

  h4 {
    display: flex;
    gap: 6px;
    align-items: center;
    margin: 0;
    font-size: 12.5px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  span {
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.flow-cards {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0;
  margin: 0;
  list-style: none;

  li {
    display: flex;
    gap: 10px;
    align-items: flex-start;
    padding: 10px 12px;
    background: var(--app-surface);
    border: 1px solid var(--app-border);
    border-radius: 10px;
    transition: border-color 0.2s ease;

    &:hover {
      border-color: rgb(99 102 241 / 26%);
    }

    p {
      margin: 0;
      font-size: 12px;
      line-height: 1.6;
      color: var(--app-text-2);
    }
  }
}

.flow-index {
  flex-shrink: 0;
  font-size: 10.5px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: #6366f1;
}

.block-empty {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--app-text-3);
}

.tool-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.tool-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px 11px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 10px;

  strong {
    font-size: 11.5px;
    color: var(--app-text-1);
  }

  small {
    font-size: 10.5px;
    line-height: 1.55;
    color: var(--app-text-3);
  }
}

.tool-type {
  align-self: flex-start;
  height: 17px;
  padding: 0 6px;
  font-size: 9.5px;
  font-weight: 600;
  line-height: 17px;
  color: #2563eb;
  background: rgb(59 130 246 / 10%);
  border-radius: 5px;

  &--plugin {
    color: #7c3aed;
    background: rgb(124 58 237 / 10%);
  }

  &--skill {
    color: #d97706;
    background: rgb(217 119 6 / 10%);
  }

  &--kb {
    color: #059669;
    background: rgb(5 150 105 / 10%);
  }
}

.preview-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 16px;
  margin-top: 16px;
  border-top: 1px solid var(--app-border);
}

/* ---------------------------------------------------------------- 伴生沙箱 */
.sandbox {
  position: sticky;
  top: 12px;
}

.sandbox-card {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 152px);
  min-height: 520px;
  max-height: 780px;
  overflow: hidden;
  background: linear-gradient(180deg, #fff, #fbfcff 46%, #f5f8fd);
  border: 1px solid var(--app-border);
  border-radius: 20px;
  box-shadow: 0 20px 50px rgb(15 23 42 / 9%);
}

.sandbox-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 15px 17px;
  background: rgb(255 255 255 / 84%);
  border-bottom: 1px solid rgb(15 23 42 / 6%);
  backdrop-filter: blur(12px);
}

.sandbox-title {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;

  strong {
    display: block;
    overflow: hidden;
    font-size: 12.5px;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    display: block;
    margin-top: 1px;
    font-size: 10px;
    color: var(--app-text-3);
  }
}

.sandbox-orb {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  font-size: 16px;
  background: linear-gradient(135deg, rgb(59 130 246 / 14%), rgb(139 92 246 / 14%));
  border: 1px solid rgb(99 102 241 / 16%);
  border-radius: 10px;
}

.sandbox-live {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  font-size: 10px;
  font-weight: 600;
  color: #047857;
  background: rgb(16 185 129 / 9%);
  border-radius: 999px;

  i {
    width: 5px;
    height: 5px;
    background: #10b981;
    border-radius: 50%;
  }

  &.running {
    color: #4338ca;
    background: rgb(99 102 241 / 9%);

    i {
      background: #6366f1;
      animation: pulse 1s infinite;
    }
  }
}

.sandbox-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 12px;
  padding: 16px 15px 12px;
  overflow-y: auto;
  background: radial-gradient(circle at 20% 0%, rgb(99 102 241 / 5%), transparent 55%);
  scroll-behavior: smooth;
}

.sandbox-hint {
  margin: 0;
  font-size: 10px;
  color: var(--app-text-3);
  text-align: center;
}

.bubble {
  max-width: 90%;
  padding: 11px 14px;
  background: #fff;
  border: 1px solid rgb(15 23 42 / 6%);
  border-radius: 16px 16px 16px 6px;
  box-shadow: 0 5px 16px rgb(15 23 42 / 4%);

  p {
    margin: 0;
    font-size: 12px;
    line-height: 1.75;
    color: var(--app-text-1);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  small {
    display: block;
    margin-top: 6px;
    font-size: 9.5px;
    color: var(--app-text-3);
  }

  &--user {
    align-self: flex-end;
    background: linear-gradient(135deg, #eef2ff, #f5f3ff);
    border-color: rgb(99 102 241 / 14%);
    border-radius: 16px 16px 6px 16px;
  }
}

.bubble-enter-active,
.bubble-leave-active {
  transition:
    opacity 0.3s ease,
    transform 0.3s ease;
}

.bubble-enter-from,
.bubble-leave-to {
  opacity: 0;
  transform: translateY(6px);
}

.sandbox-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 10px;
  align-items: center;
  justify-content: center;
  padding: 30px 0;
  color: var(--app-text-3);

  .empty-orb {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    font-size: 19px;
    color: #6366f1;
    background: rgb(99 102 241 / 8%);
    border-radius: 50%;
    animation: pulse 2.4s infinite;
  }

  p {
    margin: 0;
    font-size: 11px;
  }
}

.sandbox-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 11px 15px;
  background: rgb(255 255 255 / 86%);
  border-top: 1px solid rgb(15 23 42 / 6%);
}

.sandbox-meta {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: 10px;
  color: var(--app-text-3);
}

.sandbox-run {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  height: 29px;
  padding: 0 11px;
  font-size: 10.5px;
  font-weight: 600;
  color: #4338ca;
  cursor: pointer;
  background: rgb(99 102 241 / 8%);
  border: 1px solid rgb(99 102 241 / 16%);
  border-radius: 8px;
  transition:
    background 0.2s ease,
    opacity 0.2s ease;

  &:hover:not(:disabled) {
    background: rgb(99 102 241 / 14%);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.55;
  }
}

.spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@keyframes pulse {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }
  50% {
    opacity: 0.35;
    transform: scale(0.82);
  }
}

/* ---------------------------------------------------------------- 响应式 */
@media (max-width: 1180px) {
  .workbench {
    grid-template-columns: minmax(0, 1fr) 330px;
  }
}

@media (max-width: 1024px) {
  .workbench {
    grid-template-columns: minmax(0, 1fr);
  }

  .sandbox {
    position: static;
  }

  .sandbox-card {
    height: auto;
    min-height: 420px;
    max-height: 560px;
  }

  .conflict-card {
    flex-wrap: wrap;
  }

  .conflict-fix {
    margin-left: 44px;
  }
}

@media (max-width: 720px) {
  .copilot-console {
    position: static;
    padding: 13px;
  }

  .console-head {
    flex-wrap: wrap;
  }

  .console-live {
    margin-left: auto;
  }

  .config-card {
    padding: 16px;
  }

  .cap-grid,
  .switch-row,
  .tool-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .conflict-fix {
    width: 100%;
    margin-left: 0;
  }
}

/* ---------------------------------------------------------------- 暗色主题 */
:global(html.dark .workbench .copilot-console) {
  background: linear-gradient(135deg, rgb(26 30 38 / 92%), rgb(22 26 34 / 86%));
  border-color: rgb(129 140 248 / 20%);
  box-shadow: 0 16px 38px rgb(0 0 0 / 34%);
}

:global(html.dark .workbench .copilot-console.is-open) {
  background: rgb(24 28 36 / 88%);
  border-color: rgb(129 140 248 / 38%);
  box-shadow: 0 22px 52px rgb(0 0 0 / 42%);
}

:global(html.dark .workbench .console-input .el-input__wrapper) {
  background: rgb(255 255 255 / 5%);
  box-shadow: 0 0 0 1px rgb(255 255 255 / 8%) inset;
}

:global(html.dark .workbench .console-input .el-input__wrapper.is-focus) {
  box-shadow:
    0 0 0 1.5px rgb(129 140 248 / 55%) inset,
    0 6px 18px rgb(0 0 0 / 30%);
}

:global(html.dark .workbench .console-reply) {
  background: linear-gradient(135deg, rgb(99 102 241 / 12%), rgb(139 92 246 / 10%));
  border-color: rgb(129 140 248 / 20%);
}

:global(html.dark .workbench .reply-notes span) {
  color: #c7d2fe;
  background: rgb(255 255 255 / 6%);
  border-color: rgb(129 140 248 / 22%);
}

:global(html.dark .workbench .conflict-scan) {
  color: var(--app-text-3);
  background: rgb(255 255 255 / 4%);
  border-color: rgb(148 163 184 / 26%);
}

:global(html.dark .workbench .conflict-card) {
  background: linear-gradient(135deg, rgb(245 158 11 / 12%), rgb(245 158 11 / 7%));
  border-color: rgb(245 158 11 / 28%);
  box-shadow: 0 10px 26px rgb(0 0 0 / 28%);
}

:global(html.dark .workbench .conflict-card.is-error) {
  background: linear-gradient(135deg, rgb(244 63 94 / 13%), rgb(244 63 94 / 8%));
  border-color: rgb(244 63 94 / 30%);
}

:global(html.dark .workbench .conflict-target) {
  background: rgb(255 255 255 / 7%);
}

:global(html.dark .workbench .sandbox-card) {
  background: linear-gradient(180deg, #181b21, #15181e 46%, #14171c);
  border-color: var(--app-border);
  box-shadow: 0 20px 50px rgb(0 0 0 / 38%);
}

:global(html.dark .workbench .sandbox-head) {
  background: rgb(24 28 36 / 86%);
  border-bottom-color: rgb(255 255 255 / 6%);
}

:global(html.dark .workbench .sandbox-body) {
  background: radial-gradient(circle at 20% 0%, rgb(99 102 241 / 10%), transparent 55%);
}

:global(html.dark .workbench .bubble) {
  background: rgb(255 255 255 / 5%);
  border-color: rgb(255 255 255 / 8%);
  box-shadow: 0 5px 16px rgb(0 0 0 / 26%);
}

:global(html.dark .workbench .bubble--user) {
  background: linear-gradient(135deg, rgb(99 102 241 / 18%), rgb(139 92 246 / 16%));
  border-color: rgb(129 140 248 / 24%);
}

:global(html.dark .workbench .sandbox-foot) {
  background: rgb(24 28 36 / 86%);
  border-top-color: rgb(255 255 255 / 6%);
}
</style>
