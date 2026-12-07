﻿<template>
  <div class="page-container agent-studio">
    <section v-if="stage !== 'created'" class="studio-hero">
      <div class="hero-orb hero-orb--a" />
      <div class="hero-orb hero-orb--b" />
      <div class="hero-inner">
        <h1>一句话，生成你的<span>智能体</span></h1>
        <p class="hero-sub">描述你想要的智能体，Weftrix 自动匹配能力并生成配置</p>
        <span class="hero-accent" aria-hidden="true" />

        <div
          class="composer"
          :class="{ busy: stage === 'generating', dragging: dragOver }"
          @dragover.prevent="dragOver = true"
          @dragleave.prevent="dragOver = false"
          @drop.prevent="onDrop"
        >
          <el-input
            v-model="prompt"
            type="textarea"
            :rows="5"
            resize="none"
            :disabled="stage === 'generating'"
            placeholder="例如：帮我创建一个 Docker 运维专家，能够查看容器状态、分析日志、排查容器故障……"
            @keydown.ctrl.enter="requestGenerate"
            @keydown.meta.enter="requestGenerate"
            @blur="onPromptBlur"
            @paste="onPaste"
          />

          <div v-if="attachments.length" class="attach-list">
            <div
              v-for="item in attachments"
              :key="item.id"
              class="attach-item"
              :class="{ image: item.isImage }"
            >
              <img v-if="item.isImage" :src="item.previewUrl" :alt="item.name" />
              <span v-else class="attach-icon">
                <el-icon><Document /></el-icon>
              </span>
              <div class="attach-meta">
                <strong>{{ item.name }}</strong>
                <small>{{ item.isImage ? '图片' : '文档' }} · {{ formatSize(item.size) }}</small>
              </div>
              <button
                type="button"
                class="attach-remove"
                aria-label="移除附件"
                @click="removeAttachment(item.id)"
              >
                ×
              </button>
            </div>
          </div>

          <div class="composer-foot">
            <div class="foot-left">
              <label
                class="upload-btn"
                :class="{ disabled: stage === 'generating' }"
                title="上传 PDF / Word / Excel / PPT / 文本 / 图片"
              >
                <el-icon><Paperclip /></el-icon>
                <span>上传文件</span>
                <input
                  type="file"
                  multiple
                  :accept="ACCEPT_TYPES"
                  :disabled="stage === 'generating'"
                  @change="onFilesPicked"
                />
              </label>
              <span class="foot-divider" aria-hidden="true" />
              <div class="example-chips">
                <button
                  v-for="item in examples"
                  :key="item.label"
                  type="button"
                  class="example-chip"
                  :disabled="stage === 'generating'"
                  @click="prompt = item.text"
                >
                  {{ item.label }}
                </button>
              </div>
            </div>
            <div class="foot-right">
              <div class="model-pill">
                <el-icon class="model-pill-icon"><Cpu /></el-icon>
                <span class="model-pill-label">运行模型</span>
                <el-select
                  v-model="modelId"
                  class="model-select"
                  clearable
                  placeholder="跟随平台默认"
                  :disabled="stage === 'generating'"
                >
                  <el-option
                    v-for="item in models"
                    :key="item.id"
                    :value="item.id"
                    :label="`${item.model}${item.name && item.name !== item.model ? `（${item.name}）` : ''}${item.is_active ? ' · 默认' : ''}`"
                  >
                    <span class="model-option-name">{{ item.name }}</span>
                    <span class="model-option-sub">{{ item.model }}</span>
                  </el-option>
                </el-select>
              </div>
              <el-button
                class="gen-btn"
                type="primary"
                size="large"
                :loading="stage === 'generating'"
                @click="requestGenerate"
              >
                一键生成智能体
                <el-icon class="el-icon--right"><ArrowRight /></el-icon>
              </el-button>
            </div>
          </div>
        </div>
        <div class="hero-tip">
          <span>AI 将自动分析需求，匹配 MCP / 插件 / 技能 / 知识库并生成可用配置</span>
          <span class="hero-tip-sub">
            支持粘贴 / 拖拽 PDF、Word、Excel、PPT 等文件（最多 {{ MAX_ATTACHMENTS }} 个，单个 ≤ 20MB）·
            Ctrl / ⌘ + Enter 快速生成
          </span>
        </div>
      </div>
    </section>

    <section v-if="stage === 'generating'" class="studio-card steps-card">
      <div class="card-head">
        <div>
          <h3>AI 正在自动配置</h3>
          <p>
            解析需求 → 匹配平台能力 → 生成提示词 → 校验配置
            <span class="elapsed">· 已用时 {{ elapsedSec }}s</span>
          </p>
          <p v-if="elapsedSec > 25" class="slow-hint">
            当前模型生成较慢，通常需要 1~3 分钟，请保持页面打开
          </p>
          <p v-if="resumedGeneration" class="resume-hint">
            已恢复刷新前的生成任务，完成后会自动展示配置
          </p>
        </div>
        <div class="head-actions">
          <span class="live-dot">生成中</span>
          <el-button
            class="cancel-gen-btn"
            size="small"
            plain
            type="danger"
            @click="cancelGeneration"
          >
            取消生成
          </el-button>
        </div>
      </div>
      <div class="steps">
        <div
          v-for="(step, index) in genSteps"
          :key="step.title"
          class="step"
          :class="{
            done: index < stepIndex,
            active: index === stepIndex,
            pending: index > stepIndex,
            warn: index === 1 && capabilityGap
          }"
        >
          <span class="step-icon">
            <el-icon v-if="index < stepIndex"><Check /></el-icon>
            <el-icon v-else-if="index === stepIndex" class="spin"><Loading /></el-icon>
            <span v-else class="step-num">{{ index + 1 }}</span>
          </span>
          <div class="step-text">
            <strong>
              {{ step.title }}
              <span v-if="index === 1 && capabilityGap" class="step-warn-ico">⚠️</span>
            </strong>
            <small>{{ step.desc }}</small>
            <small v-if="index === 1 && capabilityGap" class="step-warn-text">
              {{ capabilityGap }}
            </small>
          </div>
          <span v-if="index < genSteps.length - 1" class="step-line" />
        </div>
      </div>
    </section>

    <AgentWorkbench
      v-if="stage === 'preview' && preview"
      :config="preview"
      :catalog="catalog"
      :warnings="warnings"
      :creating="creating"
      @back="resetAll"
      @create="confirmCreate"
      @kb-change="onKbChange"
    />

    <section v-if="stage === 'created' && created" class="studio-card success-card">
      <div class="success-mark"><el-icon><Check /></el-icon></div>
      <h2>智能体创建成功</h2>
      <p class="success-desc">已保存到平台 Agent 管理体系，可直接体验或发布到外部系统。</p>
      <div class="success-agent">
        <span class="agent-avatar agent-avatar--lg">{{ created.deployment.appearance?.icon || '🤖' }}</span>
        <div>
          <strong>{{ created.deployment.name }}</strong>
          <small>{{ created.deployment.description || '暂无描述' }}</small>
          <div class="success-meta">
            <el-tag size="small" effect="plain">{{ created.deployment.agent_id }}</el-tag>
            <el-tag size="small" type="success" effect="light">已启用</el-tag>
            <el-tag v-if="created.deployment.preset_kb_name" size="small" effect="plain">
              知识库 · {{ created.deployment.preset_kb_name }}
            </el-tag>
          </div>
        </div>
      </div>
      <div class="success-actions">
        <el-button type="primary" @click="experience(created.deployment)">
          <el-icon><ChatDotRound /></el-icon> 立即体验
        </el-button>
        <el-button type="success" plain @click="goPublish(created.deployment)">
          <el-icon><Promotion /></el-icon> 发布与集成
        </el-button>
        <el-button @click="goMyAgents">
          <el-icon><Collection /></el-icon> 我的智能体
        </el-button>
      </div>
    </section>

  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowRight,
  ChatDotRound,
  Check,
  Collection,
  Cpu,
  Document,
  Loading,
  Paperclip,
  Promotion
} from '@element-plus/icons-vue'
import type { AgentDeployment } from '@/api/agents'
import { MAX_ATTACHMENTS, useAgentStudio } from '@/composables/agentStudio'
import AgentWorkbench from './AgentWorkbench.vue'

const router = useRouter()

const examples = [
  {
    label: 'AIOps 运维',
    text: 'AIOps 运维助手：查询 Prometheus 指标、分析 Grafana 日志并结合 SkyWalking 链路定位故障'
  },
  {
    label: '知识库问答',
    text: '知识库问答助手：基于产品文档与知识库回答问题，并给出引用来源'
  },
  {
    label: '数据分析',
    text: '数据分析助手：读取 Excel 报表，生成趋势分析与结论摘要'
  }
]

/** 允许上传的附件类型（与后端 agentStudio 支持的解析类型保持一致） */
const ACCEPT_TYPES =
  '.pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.json,.log,.html,.png,.jpg,.jpeg,.webp,.gif,.bmp'

const genSteps = computed(() => [
  { title: '解析需求', desc: '理解场景、目标与约束' },
  { title: '匹配能力', desc: '检索 MCP / 插件 / 技能 / 知识库' },
  { title: '生成配置', desc: '编写提示词与工作流程' },
  { title: '校验配置', desc: '校验能力可用性与参数' }
])

const {
  stage,
  prompt,
  attachments,
  modelId,
  models,
  stepIndex,
  elapsedSec,
  preview,
  warnings,
  catalog,
  creating,
  created,
  capabilityGap,
  resumedGeneration,
  analyzeCapabilities,
  addFiles,
  removeAttachment,
  ensureCatalog,
  generate,
  cancelGeneration,
  resumePendingGeneration,
  confirmCreate,
  resetAll,
  onKbChange
} = useAgentStudio()

const dragOver = ref(false)
let suggestTimer: number | undefined

function requestGenerate() {
  if (stage.value === 'generating') return
  if (!prompt.value.trim() && !attachments.value.length) {
    ElMessage.warning('请先描述要创建的智能体，或上传参考文件')
    return
  }
  analyzeCapabilities(prompt.value)
  void generate()
}

function onPromptBlur() {
  analyzeCapabilities(prompt.value)
}

watch(prompt, (value) => {
  if (stage.value !== 'idle') return
  if (suggestTimer !== undefined) window.clearTimeout(suggestTimer)
  suggestTimer = window.setTimeout(() => {
    analyzeCapabilities(value)
  }, 900)
})

// 目录加载完成后补一次预判（首次进入时目录可能晚于输入）
watch(catalog, (value) => {
  if (value && prompt.value.trim() && stage.value === 'idle') {
    analyzeCapabilities(prompt.value)
  }
})

function onDrop(event: DragEvent) {
  dragOver.value = false
  addFiles(Array.from(event.dataTransfer?.files || []))
}

function onFilesPicked(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files?.length) addFiles(Array.from(input.files))
  input.value = ''
}

function onPaste(event: ClipboardEvent) {
  const files: File[] = []
  const items = event.clipboardData?.items
  if (items) {
    for (const item of items) {
      if (item.kind !== 'file') continue
      const file = item.getAsFile()
      if (file) files.push(file)
    }
  }
  const pastedFiles = event.clipboardData?.files
  if (!files.length && pastedFiles) files.push(...Array.from(pastedFiles))
  if (files.length) {
    event.preventDefault()
    addFiles(files)
  }
}

function formatSize(size: number) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function experience(agent: AgentDeployment) {
  router.push(`/agents/${agent.agent_id}/experience`)
}

function goPublish(agent: AgentDeployment) {
  router.push({ path: `/agents/${agent.agent_id}/publish` })
}

function goMyAgents() {
  router.push('/agents')
}

/** 已创建成功时再次进入「一键生成」视为重新开始，避免停留在成功页 */
function resetCreatedIfNeeded() {
  if (stage.value === 'created') resetAll()
}

function onRouteReenter(event: Event) {
  const path = (event as CustomEvent<{ path?: string }>).detail?.path
  if (path === '/agents/create') resetCreatedIfNeeded()
}

onMounted(() => {
  // 生成中 / 预览状态仍按原设计恢复；成功页在重新进入时回到创建页
  resetCreatedIfNeeded()
  // 先恢复刷新前的生成任务，再加载能力目录，避免进度条因刷新消失
  void resumePendingGeneration()
  void ensureCatalog()
  window.addEventListener('weftrix:route-reenter', onRouteReenter)
})

onBeforeUnmount(() => {
  window.removeEventListener('weftrix:route-reenter', onRouteReenter)
  if (suggestTimer !== undefined) window.clearTimeout(suggestTimer)
})
</script>

<style scoped lang="scss">
.agent-studio {
  display: flex;
  flex-direction: column;
  gap: 20px;
  width: 100%;
  max-width: none;
  margin: 0;
}

/* ---------------------------------------------------------------- Hero */
.studio-hero {
  position: relative;
  padding: 68px 32px 56px;
  overflow: hidden;
  background:
    radial-gradient(900px 420px at 50% -8%, rgb(99 102 241 / 14%), transparent 68%),
    radial-gradient(760px 380px at 8% 108%, rgb(56 189 248 / 12%), transparent 70%),
    radial-gradient(720px 360px at 96% 92%, rgb(139 92 246 / 10%), transparent 72%),
    linear-gradient(180deg, #f7faff 0%, #fbfdff 46%, var(--app-surface) 100%);
  border: 1px solid rgb(59 130 246 / 10%);
  border-radius: 24px;
  box-shadow: 0 24px 60px rgb(30 64 175 / 6%);
  animation: hero-rise 0.5s ease both;
}

/* 柔和波浪纹理 */
.studio-hero::before {
  position: absolute;
  inset: 0;
  content: '';
  background-image:
    radial-gradient(ellipse 60% 42% at 50% 0%, rgb(255 255 255 / 82%), transparent 70%),
    repeating-radial-gradient(
      circle at 50% -120%,
      transparent 0 118px,
      rgb(59 130 246 / 4%) 118px 119px
    );
  pointer-events: none;
}

.hero-orb {
  position: absolute;
  border-radius: 50%;
  filter: blur(6px);
  opacity: 0.6;
  pointer-events: none;
  animation: orb-float 14s ease-in-out infinite;

  &--a {
    top: -180px;
    right: -120px;
    width: 420px;
    height: 420px;
    background: radial-gradient(circle, rgb(99 102 241 / 24%), transparent 68%);
  }

  &--b {
    bottom: -200px;
    left: -130px;
    width: 400px;
    height: 400px;
    background: radial-gradient(circle, rgb(56 189 248 / 20%), transparent 68%);
    animation-delay: -7s;
  }
}

.hero-inner {
  position: relative;
  z-index: 1;
  max-width: 1280px;
  margin: 0 auto;
  text-align: center;

  h1 {
    margin: 0;
    font-size: clamp(30px, 3.6vw, 44px);
    font-weight: 800;
    line-height: 1.25;
    letter-spacing: -1px;
    color: #0f172a;

    span {
      color: transparent;
      background: linear-gradient(120deg, #2563eb 0%, #6366f1 48%, #8b5cf6 100%);
      background-clip: text;
      -webkit-background-clip: text;
    }
  }
}

.hero-sub {
  margin: 16px auto 0;
  font-size: 14.5px;
  line-height: 1.7;
  color: #64748b;
}

.hero-accent {
  display: block;
  width: 58px;
  height: 4px;
  margin: 20px auto 34px;
  background: linear-gradient(90deg, #3b82f6, #8b5cf6);
  border-radius: 999px;
  box-shadow: 0 4px 12px rgb(99 102 241 / 30%);
}

.composer {
  position: relative;
  max-width: 1240px;
  padding: 20px 22px 14px;
  margin: 0 auto;
  text-align: left;
  background: rgb(255 255 255 / 86%);
  border: 1px solid rgb(59 130 246 / 16%);
  border-radius: 24px;
  box-shadow:
    0 2px 4px rgb(15 23 42 / 3%),
    0 22px 50px rgb(37 99 235 / 10%),
    0 0 0 6px rgb(255 255 255 / 46%);
  backdrop-filter: blur(16px);
  transition: border-color 0.24s ease, box-shadow 0.24s ease, transform 0.24s ease;
  animation: composer-rise 0.55s 0.06s ease both;

  &:focus-within {
    border-color: rgb(99 102 241 / 46%);
    box-shadow:
      0 2px 4px rgb(15 23 42 / 3%),
      0 26px 60px rgb(37 99 235 / 16%),
      0 0 0 5px rgb(99 102 241 / 10%);
    transform: translateY(-2px);
  }

  &.dragging {
    border-color: #6366f1;
    background: color-mix(in srgb, #6366f1 4%, #fff);
    box-shadow:
      0 0 0 5px rgb(99 102 241 / 14%),
      0 22px 50px rgb(37 99 235 / 14%);
  }

  :deep(.el-textarea__inner) {
    min-height: 152px !important;
    padding: 4px 6px 8px;
    font-size: 15px;
    line-height: 1.75;
    color: #0f172a;
    background: transparent;
    box-shadow: none;

    &::placeholder {
      color: #94a3b8;
    }
  }
}

.attach-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 4px 0;
}

.attach-item {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 250px;
  padding: 6px 8px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
  transition: border-color 0.16s;

  &:hover {
    border-color: rgb(59 130 246 / 35%);
  }

  img {
    flex-shrink: 0;
    width: 30px;
    height: 30px;
    object-fit: cover;
    border-radius: 6px;
  }
}

.attach-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  font-size: 16px;
  color: #2563eb;
  background: rgb(59 130 246 / 10%);
  border-radius: 6px;
}

.attach-meta {
  min-width: 0;

  strong {
    display: block;
    overflow: hidden;
    font-size: 11.5px;
    font-weight: 600;
    color: var(--app-text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    display: block;
    margin-top: 1px;
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.attach-remove {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  padding: 0;
  font-size: 15px;
  line-height: 1;
  color: var(--app-text-3);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 5px;

  &:hover {
    color: #dc2626;
    background: rgb(220 38 38 / 10%);
  }
}

.composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 4px 2px;
  border-top: 1px solid rgb(15 23 42 / 6%);
}

.foot-left {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.upload-btn {
  position: relative;
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 14px;
  font-size: 12.5px;
  font-weight: 500;
  color: #2563eb;
  white-space: nowrap;
  cursor: pointer;
  background: rgb(59 130 246 / 8%);
  border: 1px solid rgb(59 130 246 / 18%);
  border-radius: 999px;
  transition: color 0.18s, background-color 0.18s, border-color 0.18s;

  .el-icon {
    font-size: 15px;
  }

  input {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    cursor: pointer;
    opacity: 0;
  }

  &:hover {
    color: #1d4ed8;
    background: rgb(59 130 246 / 13%);
    border-color: rgb(59 130 246 / 32%);
  }

  &.disabled {
    color: #94a3b8;
    pointer-events: none;
    background: rgb(148 163 184 / 10%);
    border-color: rgb(148 163 184 / 18%);
  }
}

.foot-divider {
  width: 1px;
  height: 18px;
  background: rgb(15 23 42 / 8%);
}

.example-chips {
  display: flex;
  flex-wrap: nowrap;
  gap: 8px;
  min-width: 0;
  overflow-x: auto;
  scrollbar-width: none;

  &::-webkit-scrollbar {
    display: none;
  }
}

.example-chip {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  height: 32px;
  padding: 0 14px;
  font-size: 12px;
  color: #475569;
  white-space: nowrap;
  cursor: pointer;
  background: rgb(255 255 255 / 70%);
  border: 1px solid rgb(59 130 246 / 14%);
  border-radius: 999px;
  transition: color 0.18s, background-color 0.18s, border-color 0.18s, transform 0.18s;

  &:hover {
    color: #4338ca;
    background: rgb(99 102 241 / 8%);
    border-color: rgb(99 102 241 / 34%);
    transform: translateY(-1px);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.5;
    transform: none;
  }
}

.foot-right {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 10px;
}

.model-pill {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 40px;
  padding: 0 10px 0 12px;
  background: rgb(255 255 255 / 78%);
  border: 1px solid rgb(59 130 246 / 14%);
  border-radius: 12px;
  transition: border-color 0.18s, box-shadow 0.18s;

  &:hover,
  &:focus-within {
    border-color: rgb(99 102 241 / 40%);
    box-shadow: 0 0 0 3px rgb(99 102 241 / 9%);
  }
}

.model-pill-icon {
  flex-shrink: 0;
  font-size: 14px;
  color: #6366f1;
}

.model-pill-label {
  flex-shrink: 0;
  font-size: 12px;
  color: #64748b;
  white-space: nowrap;
}

.model-select {
  width: 152px;

  :deep(.el-select__wrapper) {
    min-height: 28px;
    padding: 0;
    background: transparent;
    box-shadow: none;
  }

  :deep(.el-select__placeholder),
  :deep(.el-select__selected-item) {
    font-size: 12.5px;
    color: #334155;
  }

  :deep(.el-select__suffix) {
    color: #94a3b8;
  }
}

.model-option-name {
  float: left;
}

.model-option-sub {
  float: right;
  margin-left: 14px;
  font-size: 11px;
  color: var(--app-text-3);
}

.gen-btn {
  flex-shrink: 0;
  height: 44px;
  padding: 0 24px;
  font-size: 14px;
  font-weight: 600;
  color: #fff;
  background: linear-gradient(135deg, #2563eb 0%, #4f46e5 52%, #7c3aed 100%);
  border: none;
  border-radius: 12px;
  box-shadow: 0 10px 24px rgb(79 70 229 / 34%);
  transition: transform 0.18s ease, box-shadow 0.18s ease, filter 0.18s ease;

  &:hover {
    background: linear-gradient(135deg, #1d4ed8 0%, #4338ca 52%, #6d28d9 100%);
    box-shadow: 0 14px 30px rgb(79 70 229 / 42%);
    transform: translateY(-1px);
  }

  &:active {
    transform: translateY(0);
    filter: brightness(0.98);
  }
}

.hero-tip {
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-width: 1240px;
  margin: 20px auto 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: #7c8aa0;
}

.hero-tip-sub {
  font-size: 11.5px;
  color: #9aa7b8;
}

@keyframes hero-rise {
  from {
    opacity: 0;
    transform: translateY(8px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes composer-rise {
  from {
    opacity: 0;
    transform: translateY(14px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes orb-float {
  0%,
  100% {
    transform: translate3d(0, 0, 0) scale(1);
  }

  50% {
    transform: translate3d(0, 18px, 0) scale(1.04);
  }
}

/* ---------------------------------------------------------------- 通用卡片 */
.studio-card {
  padding: 20px 22px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 16px;
  box-shadow: var(--app-shadow-sm);
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;

  h3 {
    margin: 0;
    font-size: 15px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  p {
    margin: 4px 0 0;
    font-size: 12px;
    color: var(--app-text-3);
  }
}

.elapsed {
  margin-left: 4px;
  font-size: 11px;
  color: var(--app-text-3);
}

.slow-hint {
  margin-top: 4px !important;
  font-size: 11.5px !important;
  color: #b45309 !important;
}

.resume-hint {
  margin-top: 4px !important;
  font-size: 11.5px !important;
  color: #2563eb !important;
}

.live-dot {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 600;
  color: #2563eb;
  background: rgb(59 130 246 / 10%);
  border-radius: 999px;

  &::before {
    width: 6px;
    height: 6px;
    content: '';
    background: #2563eb;
    border-radius: 50%;
    animation: pulse 1.2s infinite;
  }
}

@keyframes pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.35; transform: scale(0.8); }
}

.head-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
}

.cancel-gen-btn {
  font-weight: 600;
  border-radius: 8px;
}

/* ---------------------------------------------------------------- 生成步骤 */
.steps {
  display: flex;
  gap: 10px;
}

.step {
  position: relative;
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  padding: 14px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  transition: all 0.25s;

  &.active {
    background: rgb(59 130 246 / 6%);
    border-color: rgb(59 130 246 / 40%);
  }

  &.done {
    background: rgb(34 197 94 / 5%);
    border-color: rgb(34 197 94 / 25%);
  }

  &.pending {
    opacity: 0.55;
  }
}

.step-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  font-size: 13px;
  font-weight: 700;
  color: #fff;
  background: #2563eb;
  border-radius: 9px;

  .step.done & {
    background: #22c55e;
  }

  .step.pending & {
    color: var(--app-text-3);
    background: var(--app-surface-soft);
  }
}

.step-num {
  font-size: 12px;
}

.spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.step-text {
  min-width: 0;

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

/* ---------------------------------------------------------------- 预览 */
.agent-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  font-size: 20px;
  background: linear-gradient(135deg, rgb(59 130 246 / 16%), rgb(109 94 252 / 16%));
  border: 1px solid rgb(59 130 246 / 18%);
  border-radius: 11px;

  &--lg {
    width: 54px;
    height: 54px;
    font-size: 27px;
    border-radius: 15px;
  }
}

/* ---------------------------------------------------------------- 成功 */
.success-card {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: max(520px, calc(100vh - 170px));
  padding: 64px 24px;
  text-align: center;
  background:
    radial-gradient(760px 300px at 50% 0%, rgb(34 197 94 / 13%), transparent 70%),
    radial-gradient(900px 420px at 50% 115%, rgb(59 130 246 / 9%), transparent 72%),
    var(--app-surface);

  h2 {
    margin: 18px 0 8px;
    font-size: 24px;
    font-weight: 800;
    color: var(--app-text-1);
  }
}

.success-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 52px;
  height: 52px;
  font-size: 25px;
  color: #fff;
  background: linear-gradient(135deg, #22c55e, #16a34a);
  border-radius: 50%;
  box-shadow: 0 10px 24px rgb(34 197 94 / 30%);
}

.success-desc {
  margin: 0 0 24px;
  font-size: 13.5px;
  color: var(--app-text-3);
}

.success-agent {
  display: flex;
  align-items: center;
  gap: 14px;
  width: min(560px, 100%);
  padding: 16px 20px;
  text-align: left;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 14px;

  strong {
    display: block;
    font-size: 15px;
    color: var(--app-text-1);
  }

  small {
    display: block;
    margin-top: 3px;
    font-size: 12px;
    color: var(--app-text-3);
  }
}

.success-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.success-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 26px;
}

/* ---------------- 能力缺口提示 ---------------- */
.step-warn-ico {
  margin-left: 4px;
  font-size: 11px;
}

.step-warn-text {
  display: block;
  margin-top: 2px;
  font-size: 10.5px;
  line-height: 1.5;
  color: #b45309;
}

.step.warn .step-icon {
  color: #d97706;
}

/* ---------------------------------------------------------------- 暗色主题 */
:global(html.dark .agent-studio .studio-hero) {
  background:
    radial-gradient(900px 420px at 50% -8%, rgb(99 102 241 / 22%), transparent 68%),
    radial-gradient(760px 380px at 8% 108%, rgb(56 189 248 / 12%), transparent 70%),
    radial-gradient(720px 360px at 96% 92%, rgb(139 92 246 / 14%), transparent 72%),
    linear-gradient(180deg, #121725 0%, #141a26 50%, #151b26 100%);
  border-color: rgb(129 140 248 / 16%);
  box-shadow: 0 24px 60px rgb(0 0 0 / 32%);
}

:global(html.dark .agent-studio .studio-hero::before) {
  opacity: 0.3;
}

:global(html.dark .agent-studio .hero-inner h1) {
  color: var(--app-text-1);
}

:global(html.dark .agent-studio .hero-sub) {
  color: var(--app-text-3);
}

:global(html.dark .agent-studio .composer) {
  background: rgb(23 27 35 / 84%) !important;
  border-color: rgb(129 140 248 / 20%) !important;
  box-shadow:
    0 22px 50px rgb(0 0 0 / 36%),
    0 0 0 6px rgb(255 255 255 / 2%) !important;
}

:global(html.dark .agent-studio .composer:focus-within) {
  border-color: rgb(129 140 248 / 42%) !important;
  box-shadow:
    0 26px 60px rgb(0 0 0 / 42%),
    0 0 0 5px rgb(99 102 241 / 14%) !important;
}

:global(html.dark .agent-studio .composer .el-textarea__inner) {
  color: var(--app-text-1);
}

:global(html.dark .agent-studio .composer .el-textarea__inner::placeholder) {
  color: var(--app-text-3);
}

:global(html.dark .agent-studio .composer-foot) {
  border-top-color: rgb(255 255 255 / 7%);
}

:global(html.dark .agent-studio .upload-btn) {
  color: #c7d2fe;
  background: rgb(99 102 241 / 16%);
  border-color: rgb(129 140 248 / 26%);
}

:global(html.dark .agent-studio .upload-btn:hover) {
  color: #e0e7ff;
  background: rgb(99 102 241 / 24%);
  border-color: rgb(129 140 248 / 40%);
}

:global(html.dark .agent-studio .foot-divider) {
  background: rgb(255 255 255 / 10%);
}

:global(html.dark .agent-studio .example-chip) {
  color: var(--app-text-2);
  background: rgb(255 255 255 / 4%);
  border-color: rgb(129 140 248 / 18%);
}

:global(html.dark .agent-studio .example-chip:hover) {
  color: #c7d2fe;
  background: rgb(99 102 241 / 18%);
  border-color: rgb(129 140 248 / 38%);
}

:global(html.dark .agent-studio .model-pill) {
  background: rgb(255 255 255 / 4%);
  border-color: rgb(129 140 248 / 18%);
}

:global(html.dark .agent-studio .model-pill-label),
:global(html.dark .agent-studio .hero-tip) {
  color: var(--app-text-3);
}

:global(html.dark .agent-studio .hero-tip-sub) {
  color: var(--app-text-3);
  opacity: 0.72;
}

:global(html.dark .agent-studio .model-select .el-select__selected-item),
:global(html.dark .agent-studio .model-select .el-select__placeholder) {
  color: var(--app-text-2);
}

/* ---------------------------------------------------------------- 响应式 */
@media (max-width: 960px) {
  .studio-hero {
    padding: 54px 22px 44px;
  }

  .steps {
    flex-wrap: wrap;
  }

  .step {
    flex: 1 1 44%;
  }

  .composer-foot {
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
  }

  .foot-right {
    justify-content: flex-end;
  }
}

@media (max-width: 720px) {
  .studio-hero {
    padding: 40px 14px 34px;
    border-radius: 20px;
  }

  .hero-inner h1 {
    letter-spacing: -0.5px;
  }

  .hero-sub {
    font-size: 13px;
  }

  .composer {
    padding: 16px 14px 12px;
    border-radius: 20px;
  }

  .composer :deep(.el-textarea__inner) {
    min-height: 128px !important;
    font-size: 14px;
  }

  .foot-left {
    flex-wrap: wrap;
    gap: 10px;
  }

  .foot-divider {
    display: none;
  }

  .foot-right {
    flex-wrap: wrap;
    justify-content: stretch;
    width: 100%;
  }

  .model-pill {
    flex: 1;
    min-width: 0;
  }

  .model-select {
    flex: 1;
    width: auto;
  }

  .gen-btn {
    flex: 1;
    min-width: 168px;
  }

  .hero-tip {
    font-size: 11.5px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .studio-hero,
  .composer,
  .hero-orb {
    animation: none;
  }
}
</style>
