<template>
  <div class="web-search-view">
    <header class="ws-head">
      <div class="head-text">
        <h3>联网搜索</h3>
        <p>
          为对话接入实时网页检索：输入框底部的「联网搜索」按条生效，回答会优先采用检索结果并标注来源链接。
        </p>
      </div>
      <div class="head-actions">
        <span class="status-chip" :class="form.enabled && configured ? 'on' : 'off'">
          <i class="status-dot" />
          {{ statusText }}
        </span>
        <el-button :icon="Refresh" circle :loading="loading" @click="load" />
      </div>
    </header>

    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon"><el-icon><Search /></el-icon></span>
          <div class="panel-text">
            <strong>搜索引擎</strong>
            <small>能力逻辑参考 WeKnora：统一请求、统一结果、统一错误与黑名单去重</small>
          </div>
        </div>
        <el-switch v-model="form.enabled" />
      </div>

      <div class="engine-grid">
        <div class="field">
          <label>搜索引擎</label>
          <el-select v-model="form.provider" placeholder="选择搜索引擎" class="engine-select">
            <el-option
              v-for="item in providers"
              :key="item.provider"
              :label="item.label"
              :value="item.provider"
            >
              <div class="engine-option">
                <span class="engine-name">{{ item.label }}</span>
                <span class="engine-tags">
                  <span v-if="item.free" class="tag free">免密钥</span>
                  <span v-if="item.requires_api_key" class="tag">需 API Key</span>
                  <span v-if="item.requires_base_url" class="tag">需实例地址</span>
                </span>
              </div>
            </el-option>
          </el-select>
          <span class="field-tip">{{ currentMeta?.description || '请选择搜索引擎' }}</span>
        </div>

        <div class="field">
          <label>
            API Key
            <span v-if="currentMeta?.requires_api_key" class="required">*</span>
          </label>
          <el-input
            v-model="form.api_key"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="hasApiKey ? '已保存，留空则沿用原密钥' : '填写服务商控制台的 API Key'"
          />
          <span class="field-tip">
            {{
              hasApiKey
                ? `已保存密钥（${savedKeyMasked}），留空或保持掩码即沿用`
                : '仅保存在本地数据库，接口返回时统一掩码'
            }}
          </span>
        </div>

        <div v-if="currentMeta?.requires_base_url" class="field">
          <label>SearXNG 实例地址 <span class="required">*</span></label>
          <el-input v-model="form.base_url" placeholder="http://127.0.0.1:8888" />
          <span class="field-tip">需在 settings.yml 中开启 <code>search.formats: [json]</code></span>
        </div>

        <div class="field">
          <label>代理地址</label>
          <el-input v-model="form.proxy_url" placeholder="可选，如 http://127.0.0.1:7890" />
          <span class="field-tip">网络受限时可让检索请求走代理</span>
        </div>

        <div class="field">
          <label>单次结果数</label>
          <el-input-number
            v-model="form.max_results"
            :min="1"
            :max="10"
            controls-position="right"
            class="number-input"
          />
          <span class="field-tip">注入提示词的网页条数，过多会稀释上下文</span>
        </div>

        <div class="field">
          <label>请求超时（秒）</label>
          <el-input-number
            v-model="form.timeout_s"
            :min="3"
            :max="120"
            controls-position="right"
            class="number-input"
          />
          <span class="field-tip">与 WeKnora 一致，慢引擎会以超时错误提示</span>
        </div>
      </div>

      <div class="sub-block">
        <div class="sub-head">
          <div class="panel-text">
            <strong>结果发布时间</strong>
            <small>为支持的服务商请求并展示 published_at</small>
          </div>
          <el-switch v-model="form.include_date" size="small" />
        </div>
        <div class="field blacklist-field">
          <label>域名黑名单</label>
          <el-input
            v-model="blacklistText"
            type="textarea"
            :rows="2"
            resize="none"
            placeholder="每行一个域名，例如 example.com；其子域也会被过滤"
          />
          <span class="field-tip">命中黑名单的网页会被丢弃，随后按 URL 去重并截断到结果数</span>
        </div>
      </div>

      <div class="panel-foot">
        <span class="dirty-hint" :class="{ show: dirty }">有未保存的修改</span>
        <el-button @click="load">重置</el-button>
        <el-button type="primary" :icon="Check" :loading="saving" @click="save">保存配置</el-button>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">
          <span class="panel-icon"><el-icon><Connection /></el-icon></span>
          <div class="panel-text">
            <strong>测试连接</strong>
            <small>使用当前表单参数发起一次真实检索（无需先保存）</small>
          </div>
        </div>
      </div>

      <div class="test-bar">
        <el-input
          v-model="testQuery"
          placeholder="测试关键词，留空则使用默认问题"
          maxlength="200"
          clearable
          @keydown.enter="runTest"
        />
        <el-button type="primary" plain :icon="Promotion" :loading="testing" @click="runTest">
          开始检索
        </el-button>
      </div>

      <div v-if="testResult" class="test-result">
        <div class="test-meta">
          <span class="meta-chip">{{ testResult.provider_label }}</span>
          <span class="meta-text">耗时 {{ testResult.latency_ms }} ms</span>
          <span class="meta-text">返回 {{ testResult.total }} 条</span>
          <span v-if="testResult.warning" class="meta-warn">{{ testResult.warning }}</span>
        </div>
        <ul v-if="testResult.results.length" class="result-list">
          <li v-for="(item, idx) in testResult.results" :key="item.url" class="result-item">
            <span class="result-index">{{ idx + 1 }}</span>
            <div class="result-body">
              <a class="result-title" :href="item.url" target="_blank" rel="noopener noreferrer">
                {{ item.title || item.url }}
              </a>
              <p class="result-snippet">{{ item.snippet || '（无摘要）' }}</p>
              <span class="result-meta">
                {{ item.source }}
                <template v-if="item.published_at"> · {{ String(item.published_at).slice(0, 10) }}</template>
              </span>
            </div>
          </li>
        </ul>
        <div v-else class="state-box empty">
          <el-icon class="state-icon"><Search /></el-icon>
          <strong>没有返回结果</strong>
          <span>连接正常时可尝试更换关键词，或检查引擎配额与网络</span>
        </div>
      </div>
      <div v-else class="state-box">
        <el-icon class="state-icon"><Promotion /></el-icon>
        <span>填写配置后点击「开始检索」，可直接验证密钥与网络</span>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Check, Connection, Promotion, Refresh, Search } from '@element-plus/icons-vue'
import {
  getWebSearchConfig,
  listWebSearchProviders,
  testWebSearch,
  updateWebSearchConfig,
  type WebSearchProviderMeta,
  type WebSearchTestResult
} from '@/api/webSearch'

const loading = ref(false)
const saving = ref(false)
const testing = ref(false)
const dirty = ref(false)
const providers = ref<WebSearchProviderMeta[]>([])
const blacklistText = ref('')
const testQuery = ref('')
const testResult = ref<WebSearchTestResult | null>(null)
const hasApiKey = ref(false)
const savedKeyMasked = ref('')
const configured = ref(false)

interface WebSearchForm {
  enabled: boolean
  provider: string
  api_key: string
  base_url: string
  proxy_url: string
  max_results: number
  include_date: boolean
  timeout_s: number
}

const form = ref<WebSearchForm>({
  enabled: false,
  provider: 'bing_rss',
  api_key: '',
  base_url: '',
  proxy_url: '',
  max_results: 5,
  include_date: false,
  timeout_s: 20
})

const currentMeta = computed(() =>
  providers.value.find((item) => item.provider === form.value.provider)
)
const statusText = computed(() => {
  if (!form.value.enabled) return '已关闭'
  return configured.value ? '运行中' : '待完善配置'
})

function detailOf(err: any, fallback: string) {
  return err?.response?.data?.detail || fallback
}

async function load() {
  loading.value = true
  try {
    const [cfgRes, providerRes] = await Promise.all([
      getWebSearchConfig(),
      listWebSearchProviders()
    ])
    const cfg = cfgRes.data
    providers.value = providerRes.data
    Object.assign(form.value, {
      enabled: cfg.enabled,
      provider: cfg.provider,
      api_key: cfg.api_key,
      base_url: cfg.base_url,
      proxy_url: cfg.proxy_url,
      max_results: cfg.max_results,
      include_date: cfg.include_date,
      timeout_s: cfg.timeout_s
    })
    hasApiKey.value = cfg.has_api_key
    savedKeyMasked.value = cfg.api_key
    configured.value = cfg.configured
    blacklistText.value = (cfg.blacklist || []).join('\n')
    dirty.value = false
  } catch (err) {
    ElMessage.error(detailOf(err, '加载联网搜索配置失败'))
  } finally {
    loading.value = false
  }
}

async function save() {
  saving.value = true
  try {
    const res = await updateWebSearchConfig({
      enabled: form.value.enabled,
      provider: form.value.provider,
      api_key: form.value.api_key,
      base_url: form.value.base_url,
      proxy_url: form.value.proxy_url,
      max_results: form.value.max_results,
      include_date: form.value.include_date,
      timeout_s: form.value.timeout_s,
      blacklist: blacklistText.value
        .split(/[\n,]/)
        .map((item) => item.trim())
        .filter(Boolean)
    })
    const data = res.data
    hasApiKey.value = data.has_api_key
    savedKeyMasked.value = data.api_key
    configured.value = data.configured
    form.value.api_key = data.api_key
    dirty.value = false
    ElMessage.success(
      data.enabled && data.configured ? '已保存，联网搜索可用' : '已保存配置'
    )
  } catch (err) {
    ElMessage.error(detailOf(err, '保存失败，请检查配置'))
  } finally {
    saving.value = false
  }
}

async function runTest() {
  testing.value = true
  try {
    const res = await testWebSearch({
      provider: form.value.provider,
      api_key: form.value.api_key,
      base_url: form.value.base_url,
      proxy_url: form.value.proxy_url,
      timeout_s: form.value.timeout_s,
      max_results: Math.min(form.value.max_results, 3),
      query: testQuery.value.trim()
    })
    testResult.value = res.data
    if (res.data.warning) ElMessage.warning(res.data.warning)
    else ElMessage.success(`检索成功，返回 ${res.data.total} 条`)
  } catch (err) {
    testResult.value = null
    ElMessage.error(detailOf(err, '测试失败，请检查引擎参数与网络'))
  } finally {
    testing.value = false
  }
}

watch(form, () => {
  if (!loading.value) dirty.value = true
}, { deep: true })

watch(blacklistText, () => {
  if (!loading.value) dirty.value = true
})

onMounted(load)
</script>

<style scoped>
.web-search-view {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 18px 20px 4px;
}

.ws-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.head-text h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--app-text-1);
  letter-spacing: 0.2px;
}

.head-text p {
  margin: 5px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.head-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
}

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 11px;
  font-size: 12px;
  font-weight: 500;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border: 1px solid transparent;
  border-radius: 999px;
}

.status-chip.on {
  color: #15803d;
  background: rgb(34 197 94 / 10%);
  border-color: rgb(34 197 94 / 22%);
}

.status-dot {
  width: 6px;
  height: 6px;
  background: currentcolor;
  border-radius: 50%;
}

.panel {
  padding: 14px 16px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-md, 10px);
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 9px;
}

.panel-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  color: var(--app-primary);
  background: var(--app-primary-soft);
  border-radius: 8px;
}

.panel-text {
  display: flex;
  flex-direction: column;
  gap: 2px;

  strong {
    font-size: 13px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.engine-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 16px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;

  label {
    font-size: 12px;
    font-weight: 500;
    color: var(--app-text-2);
  }

  code {
    padding: 1px 4px;
    font-size: 11px;
    background: var(--app-surface-soft);
    border-radius: 4px;
  }
}

.required {
  color: #ef4444;
}

.field-tip {
  font-size: 11px;
  line-height: 1.4;
  color: var(--app-text-3);
}

.engine-select,
.number-input {
  width: 100%;
}

.engine-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.engine-name {
  font-size: 13px;
}

.engine-tags {
  display: flex;
  gap: 4px;
}

.tag {
  padding: 0 5px;
  font-size: 10px;
  line-height: 16px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: 4px;
}

.tag.free {
  color: #15803d;
  background: rgb(34 197 94 / 10%);
}

.sub-block {
  padding-top: 12px;
  margin-top: 12px;
  border-top: 1px dashed var(--app-border);
}

.sub-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.blacklist-field {
  max-width: 520px;
}

.panel-foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 12px;
  margin-top: 12px;
  border-top: 1px dashed var(--app-border);
}

.dirty-hint {
  margin-right: auto;
  font-size: 11.5px;
  color: #d97706;
  opacity: 0;
  transition: opacity 0.2s;
}

.dirty-hint.show {
  opacity: 1;
}

.test-bar {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
}

.test-result {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.test-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.meta-chip {
  padding: 1px 8px;
  font-size: 11px;
  color: var(--app-primary);
  background: var(--app-primary-soft);
  border-radius: 999px;
}

.meta-warn {
  color: #d97706;
}

.result-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.result-item {
  display: flex;
  gap: 8px;
  padding: 8px 10px;
  background: var(--app-surface-soft);
  border-radius: 8px;
}

.result-index {
  flex: none;
  width: 18px;
  height: 18px;
  font-size: 10px;
  line-height: 18px;
  color: var(--app-primary);
  text-align: center;
  background: var(--app-primary-soft);
  border-radius: 5px;
}

.result-body {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.result-title {
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-primary);
  text-decoration: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.result-snippet {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--app-text-2);
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.result-meta {
  font-size: 10.5px;
  color: var(--app-text-3);
}

.state-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 22px 12px;
  font-size: 12px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: 9px;
}

.state-box.empty strong {
  font-size: 13px;
  color: var(--app-text-2);
}

.state-icon {
  font-size: 20px;
  color: var(--app-text-3);
}

@media (max-width: 900px) {
  .engine-grid {
    grid-template-columns: 1fr;
  }
}
</style>
