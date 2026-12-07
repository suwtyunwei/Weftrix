<template>
  <div class="suggest-view">
    <!-- 头部：图标 + 标题 + 状态 + 总开关（与记忆页 hero 结构一致） -->
    <header class="sg-hero">
      <div class="hero-left">
        <span class="hero-icon"><el-icon><ChatDotRound /></el-icon></span>
        <div class="hero-text">
          <div class="hero-title">
            <h3>问题推荐</h3>
            <span class="status-chip" :class="{ on: config.enabled }">
              <i class="status-dot" />
              {{ config.enabled ? '已开启' : '已关闭' }}
            </span>
          </div>
          <p>在聊天输入框上方展示引导问题，帮助用户快速发起提问；需同时开启会话 Agent 预设中的推荐</p>
        </div>
      </div>
      <div class="hero-right">
        <div class="hero-stat">
          <strong>{{ config.batch_size }}</strong>
          <span>每批数量</span>
        </div>
        <el-switch v-model="config.enabled" :loading="saving" @change="save" />
      </div>
    </header>

    <!-- 推荐设置面板 -->
    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon soft"><el-icon><SetUp /></el-icon></span>
          <div class="panel-text">
            <strong>推荐设置</strong>
            <small>总开关关闭后，所有会话不再展示推荐问题</small>
          </div>
        </div>
      </div>

      <div class="strategy-grid" :class="{ muted: !config.enabled }">
        <!-- 内容来源 -->
        <div class="strategy-card">
          <div class="strategy-top">
            <span class="strat-icon source"><el-icon><MagicStick /></el-icon></span>
          </div>
          <strong>内容来源</strong>
          <small>推荐问题的生成方式</small>
          <el-radio-group
            v-model="config.source"
            class="source-group"
            :disabled="!config.enabled"
            @change="save"
          >
            <el-radio value="kb">根据知识库生成</el-radio>
            <el-radio value="model">根据模型生成</el-radio>
          </el-radio-group>
        </div>

        <!-- 每批数量 -->
        <div class="strategy-card">
          <div class="strategy-top">
            <span class="strat-icon limit"><el-icon><Aim /></el-icon></span>
            <el-input-number
              v-model="config.batch_size"
              :min="3"
              :max="8"
              size="small"
              controls-position="right"
              class="limit-input"
              :disabled="!config.enabled"
              @change="save"
            />
          </div>
          <strong>每批数量</strong>
          <small>每次展示的推荐问题条数（3~8）</small>
        </div>
      </div>

      <!-- 来源说明：随选项切换 -->
      <div class="panel-tip">
        <el-icon><InfoFilled /></el-icon>
        <span v-if="config.source === 'model'">
          「根据模型生成」调用默认模型提炼问题：绑定知识库的会话以知识库内容为主，未绑定的会话基于最近对话上下文生成；结果缓存
          10 分钟，失败时自动回退知识库规则生成
        </span>
        <span v-else>
          「根据知识库生成」零模型调用：优先使用问答库中的真实问题，文档库基于标题与关键词生成；仅对绑定了知识库的会话生效
        </span>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Aim, ChatDotRound, InfoFilled, MagicStick, SetUp } from '@element-plus/icons-vue'
import { getSuggestConfig, updateSuggestConfig, type SuggestConfig } from '@/api/suggest'

const config = reactive<SuggestConfig>({ enabled: false, source: 'kb', batch_size: 5 })
const saving = ref(false)

onMounted(async () => {
  try {
    const res = await getSuggestConfig()
    Object.assign(config, res.data)
  } catch {
    ElMessage.error('加载问题推荐配置失败')
  }
})

async function save() {
  saving.value = true
  try {
    const res = await updateSuggestConfig({
      enabled: config.enabled,
      source: config.source,
      batch_size: config.batch_size
    })
    Object.assign(config, res.data)
    ElMessage.success('问题推荐配置已保存')
  } catch {
    ElMessage.error('保存失败，请重试')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped lang="scss">
.suggest-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px 4px;
  --sg-accent: #6366f1;
}

/* ---------- 头部 ---------- */
.sg-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 18px 20px;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  background:
    radial-gradient(120% 150% at 0% 0%, color-mix(in srgb, var(--sg-accent) 12%, transparent) 0%, transparent 58%),
    var(--app-surface);
}

.hero-left {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}

.hero-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  flex: none;
  border-radius: 13px;
  font-size: 22px;
  color: #fff;
  background: linear-gradient(135deg, #3b82f6 0%, #8b5cf6 100%);
  box-shadow: 0 8px 20px -10px rgba(99, 102, 241, 0.7);
}

.hero-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.hero-title h3 {
  margin: 0;
  font-size: 17px;
  font-weight: 650;
  color: var(--app-text-1);
  letter-spacing: 0.2px;
}

.hero-text p {
  max-width: 640px;
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.55;
  color: var(--app-text-3);
}

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 24px;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 500;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border: 1px solid transparent;
  border-radius: 999px;
  transition: all 0.2s ease;
}

.status-chip.on {
  color: #16a34a;
  background: rgba(22, 163, 74, 0.1);
  border-color: rgba(22, 163, 74, 0.22);
}

.status-dot {
  width: 6px;
  height: 6px;
  background: currentColor;
  border-radius: 50%;
}

.status-chip.on .status-dot {
  box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.16);
}

.hero-right {
  display: flex;
  flex: none;
  align-items: center;
  gap: 18px;
}

.hero-stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 54px;
}

.hero-stat strong {
  font-size: 18px;
  font-weight: 650;
  line-height: 1.1;
  color: var(--app-text-1);
  font-variant-numeric: tabular-nums;
}

.hero-stat span {
  font-size: 11px;
  color: var(--app-text-3);
}

/* ---------- 卡片 ---------- */
.panel {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 14px;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--app-border);
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.panel-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex: none;
  font-size: 15px;
  color: var(--app-text-2);
  background: var(--app-surface-soft);
  border-radius: 9px;
}

.panel-icon.soft {
  color: var(--sg-accent);
  background: color-mix(in srgb, var(--sg-accent) 10%, var(--app-surface-soft));
}

.panel-text strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-1);
}

.panel-text small {
  display: block;
  margin-top: 2px;
  font-size: 12px;
  color: var(--app-text-3);
}

/* ---------- 设置项 ---------- */
.strategy-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  padding: 14px 16px;
  transition: opacity 0.2s ease;
}

.strategy-grid.muted {
  opacity: 0.55;
}

.strategy-card {
  padding: 13px 14px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 12px;
  transition: border-color 0.18s ease;
}

.strategy-card:hover {
  border-color: color-mix(in srgb, var(--sg-accent) 32%, var(--app-border));
}

.strategy-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 9px;
}

.strat-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  font-size: 15px;
  border-radius: 9px;
}

.strat-icon.source {
  color: var(--sg-accent);
  background: color-mix(in srgb, var(--sg-accent) 10%, transparent);
}

.strat-icon.limit {
  color: #0ea5e9;
  background: rgba(14, 165, 233, 0.1);
}

.limit-input {
  width: 96px;
}

.strategy-card strong {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-1);
}

.strategy-card small {
  display: block;
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
}

/* 来源单选：紧凑排列 */
.source-group {
  margin-top: 10px;

  :deep(.el-radio) {
    margin-right: 18px;
    font-size: 12.5px;
  }
}

/* ---------- 底部提示 ---------- */
.panel-tip {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 9px 18px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-top: 1px solid var(--app-border);
}

.panel-tip .el-icon {
  flex: none;
  margin-top: 2px;
}

/* ---------- 响应式 ---------- */
@media (max-width: 720px) {
  .strategy-grid {
    grid-template-columns: 1fr;
  }

  .sg-hero {
    flex-direction: column;
    align-items: flex-start;
    gap: 12px;
  }
}
</style>
