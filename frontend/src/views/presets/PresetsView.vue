<template>
  <div class="page-container">
    <div class="page-card">
      <div class="page-header">
        <div>
          <h2 class="page-title">Agent 预设</h2>
          <p class="page-desc">预设系统提示词，聊天页选择后随会话下发给模型</p>
        </div>
        <div class="header-actions">
          <el-radio-group v-model="sourceFilter" size="small" class="source-filter">
            <el-radio-button value="all">全部 {{ presets.length }}</el-radio-button>
            <el-radio-button value="platform">自带 {{ platformCount }}</el-radio-button>
            <el-radio-button value="studio">工坊生成 {{ studioCount }}</el-radio-button>
          </el-radio-group>
          <el-button type="primary" :icon="Plus" @click="openDialog()">新建 Preset</el-button>
        </div>
      </div>

      <div v-loading="loading" class="preset-grid">
        <el-card
          v-for="p in filteredPresets"
          :key="p.id"
          class="preset-card"
          :class="{ active: p.is_active }"
          shadow="hover"
        >
          <div class="preset-head">
            <span class="preset-name" :title="p.name">{{ p.name }}</span>
            <div class="preset-tags">
              <el-tag size="small" effect="plain" :type="modeType(p.mode)">{{ modeLabel(p.mode) }}</el-tag>
              <el-tag v-if="p.origin === 'studio'" size="small" type="warning" effect="light">
                工坊生成
              </el-tag>
              <el-tag v-if="p.is_active" size="small" type="success" effect="dark">默认</el-tag>
              <el-tag size="small" effect="plain" :type="p.mcp_server_ids?.length ? 'primary' : 'info'">
                MCP {{ mcpLabel(p) }}
              </el-tag>
              <el-tag size="small" effect="plain" :type="p.plugin_ids?.length ? 'success' : 'info'">
                插件 {{ pluginLabel(p) }}
              </el-tag>
              <el-tag size="small" effect="plain" :type="p.skill_ids?.length ? 'warning' : 'info'">
                技能 {{ skillLabel(p) }}
              </el-tag>
              <el-tag
                size="small"
                effect="plain"
                :type="p.kb_dataset_id ? 'success' : 'info'"
                :title="p.kb_dataset_id ? `已绑定知识库：${p.kb_dataset_name || p.kb_dataset_id}` : '未绑定知识库，无法使用 kb_search'"
              >
                知识库 {{ p.kb_dataset_id ? p.kb_dataset_name || '已绑定' : '未绑定' }}
              </el-tag>
            </div>
          </div>
          <p class="preset-desc">{{ p.description || '暂无描述' }}</p>
          <div class="preset-prompt">{{ p.system_prompt || '（未设置系统提示词）' }}</div>
          <div class="preset-actions">
            <el-button size="small" link type="success" :disabled="p.is_active" @click="handleActivate(p.id)">
              设为默认
            </el-button>
            <el-button size="small" link type="primary" @click="openDialog(p)">编辑</el-button>
            <el-button size="small" link type="danger" @click="handleDelete(p.id)">删除</el-button>
          </div>
        </el-card>
        <el-empty v-if="!filteredPresets.length && !loading" :description="emptyText" />
      </div>
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑 Preset' : '新建 Preset'"
      width="min(760px, 94vw)"
      top="6vh"
      class="preset-dialog"
    >
      <el-form :model="form" label-width="104px" class="preset-form">
        <el-row :gutter="16">
          <el-col :span="13">
            <el-form-item label="名称" required>
              <el-input v-model="form.name" placeholder="如 标准模式 / 数据分析助手" />
            </el-form-item>
          </el-col>
          <el-col :span="11">
            <el-form-item label="模式">
              <el-select v-model="form.mode" style="width: 100%">
                <el-option label="标准 (standard)" value="standard" />
                <el-option label="运维 (aiops)" value="aiops" />
                <el-option label="编程 (coding)" value="coding" />
                <el-option label="创造 (creator)" value="creator" />
                <el-option label="插件 (plugin)" value="plugin" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="描述">
          <el-input v-model="form.description" placeholder="简要说明适用场景" />
        </el-form-item>
        <el-form-item label="启用 MCP">
          <el-checkbox v-model="form.mcp_inherit" class="inherit-check">
            继承全部（含后续新增的服务器）
          </el-checkbox>
          <el-select
            v-model="form.mcp_server_ids"
            multiple
            clearable
            :disabled="form.mcp_inherit"
            :placeholder="form.mcp_inherit ? '已继承全部已启用的 MCP 服务器' : '不选择则不启用 MCP'"
            style="width: 100%"
          >
            <el-option
              v-for="m in mcpServers"
              :key="m.id"
              :label="m.name"
              :value="m.id"
              :disabled="!m.enabled"
            />
          </el-select>
          <div class="form-tip">
            仅选中服务器的工具会注入该 Preset 的对话；不选择则禁用 MCP
          </div>
        </el-form-item>
        <el-form-item label="启用插件">
          <el-checkbox v-model="form.plugin_inherit" class="inherit-check">
            继承全部（含后续新增的插件）
          </el-checkbox>
          <el-select
            v-model="form.plugin_ids"
            multiple
            clearable
            :disabled="form.plugin_inherit"
            :placeholder="form.plugin_inherit ? '已继承全部已启用的插件' : '不选择则不启用插件'"
            style="width: 100%"
          >
            <el-option
              v-for="pl in plugins"
              :key="pl.id"
              :label="`${pl.name}（${pl.kind === 'prompt' ? '指令' : '工具'}）`"
              :value="pl.id"
              :disabled="!pl.enabled"
            />
          </el-select>
          <div class="form-tip">
            仅选中插件的指令与工具会注入该 Preset 的对话；在「插件安装」页管理插件本体
          </div>
        </el-form-item>
        <el-form-item label="绑定技能">
          <el-select
            v-model="form.skill_ids"
            multiple
            clearable
            filterable
            :placeholder="form.skill_ids.length ? '已绑定技能' : '不选择则不绑定技能'"
            style="width: 100%"
          >
            <el-option
              v-for="s in skills"
              :key="s.id"
              :label="s.name"
              :value="s.id"
              :disabled="!s.enabled"
            />
          </el-select>
          <div class="form-tip">
            仅选中技能的指令会注入该 Preset 的对话；未绑定的预设不受技能影响，在「设置 → 技能」中管理技能本体
          </div>
        </el-form-item>
        <el-form-item label="绑定知识库">
          <el-select
            v-model="form.kb_dataset_id"
            clearable
            filterable
            :loading="kbLoading"
            placeholder="不绑定则不启用知识库检索"
            style="width: 100%"
            @change="onKbChange"
          >
            <el-option
              v-for="d in kbDatasets"
              :key="d.id"
              :label="d.name"
              :value="d.id"
            />
          </el-select>
          <div class="form-tip" :class="{ 'form-tip--error': kbError }">
            {{ kbError || '仅绑定后该预设才能使用该知识库；知识库连接在「设置 → 能力集成 → 知识库对接」中配置' }}
          </div>
        </el-form-item>
        <el-form-item label="系统提示词">
          <el-input
            v-model="form.system_prompt"
            type="textarea"
            :rows="8"
            placeholder="你是一名专业的智能助手，擅长……"
          />
        </el-form-item>
        <el-form-item label="输出来源引用">
          <el-switch v-model="form.citation_enabled" :disabled="!form.kb_dataset_id" />
          <div class="form-tip">
            {{
              form.kb_dataset_id
                ? '开启后，回答中使用知识库检索结果的内容会标注来源，正文出现可点击的引用标记'
                : '未绑定知识库，该开关不生效'
            }}
          </div>
        </el-form-item>
        <el-form-item label="对话问题推荐">
          <el-switch v-model="form.suggest_enabled" />
          <div class="form-tip">
            {{
              form.kb_dataset_id
                ? '启用后，使用该预设的会话会在输入框上方展示推荐问题；内容来源在「设置 → 智能体 → 问题推荐」中配置'
                : '启用后，来源为「根据模型生成」时将基于对话上下文推荐问题（来源为「根据知识库生成」需绑定知识库）'
            }}
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { activatePreset, createPreset, deletePreset, listPresets, updatePreset } from '@/api/presets'
import { listMcpServers } from '@/api/mcp'
import { listPlugins } from '@/api/plugins'
import { listSkills } from '@/api/skills'
import { listSavedKnowledgeBaseDatasets } from '@/api/knowledgeBase'
import type { KnowledgeBaseDataset, McpServer, Plugin, Preset, Skill } from '@/types'

type PresetSourceFilter = 'all' | 'platform' | 'studio'

const presets = ref<Preset[]>([])
// 来源筛选：自带（平台/手动）与智能体工坊自动生成分开查看
const sourceFilter = ref<PresetSourceFilter>('all')
const studioCount = computed(
  () => presets.value.filter((item) => item.origin === 'studio').length
)
const platformCount = computed(() => presets.value.length - studioCount.value)
const filteredPresets = computed(() => {
  if (sourceFilter.value === 'studio') {
    return presets.value.filter((item) => item.origin === 'studio')
  }
  if (sourceFilter.value === 'platform') {
    return presets.value.filter((item) => item.origin !== 'studio')
  }
  return presets.value
})
const emptyText = computed(() => {
  if (sourceFilter.value === 'studio') return '暂无工坊生成的预设'
  if (sourceFilter.value === 'platform') return '暂无自带预设'
  return '暂无 Preset'
})
const mcpServers = ref<McpServer[]>([])
const plugins = ref<Plugin[]>([])
const skills = ref<Skill[]>([])
const kbDatasets = ref<KnowledgeBaseDataset[]>([])
const kbLoading = ref(false)
const kbError = ref('')
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const editingId = ref<string | null>(null)

const form = reactive({
  name: '',
  description: '',
  system_prompt: '',
  mode: 'standard' as Preset['mode'],
  mcp_inherit: true,
  plugin_inherit: true,
  mcp_server_ids: [] as string[],
  plugin_ids: [] as string[],
  skill_ids: [] as string[],
  kb_dataset_id: null as string | null,
  kb_dataset_name: '',
  citation_enabled: true,
  suggest_enabled: false
})

async function loadPresets() {
  loading.value = true
  try {
    const res = await listPresets()
    presets.value = res.data
  } finally {
    loading.value = false
  }
}

async function loadMcpServers() {
  const res = await listMcpServers()
  mcpServers.value = res.data
}

async function loadPlugins() {
  try {
    const res = await listPlugins()
    plugins.value = res.data
  } catch {
    plugins.value = []
  }
}

async function loadSkills() {
  try {
    const res = await listSkills()
    skills.value = res.data
  } catch {
    skills.value = []
  }
}

function openDialog(row?: Preset) {
  editingId.value = row?.id ?? null
  Object.assign(form, {
    name: row?.name ?? '',
    description: row?.description ?? '',
    system_prompt: row?.system_prompt ?? '',
    mode: row?.mode ?? 'standard',
    // null 表示继承全部（含后续新增）；未设置的旧数据同样视为继承
    mcp_inherit: row ? row.mcp_server_ids === null : true,
    plugin_inherit: row ? row.plugin_ids === null : true,
    mcp_server_ids: row?.mcp_server_ids ?? [],
    plugin_ids: row?.plugin_ids ?? [],
    skill_ids: row?.skill_ids ?? [],
    kb_dataset_id: row?.kb_dataset_id ?? null,
    kb_dataset_name: row?.kb_dataset_name ?? '',
    // 旧数据无该字段时按开启处理（与后端默认一致）
    citation_enabled: row?.citation_enabled ?? true,
    suggest_enabled: row?.suggest_enabled ?? false
  })
  dialogVisible.value = true
  void loadKbDatasets()
}

async function loadKbDatasets() {
  kbLoading.value = true
  kbError.value = ''
  try {
    const res = await listSavedKnowledgeBaseDatasets()
    kbDatasets.value = res.data.datasets
  } catch (err) {
    const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    kbDatasets.value = []
    kbError.value = detail || '知识库未配置或连接失败，请先完成知识库对接'
  } finally {
    kbLoading.value = false
  }
}

function onKbChange(id: string | null) {
  const hit = kbDatasets.value.find((d) => d.id === id)
  form.kb_dataset_name = hit?.name ?? ''
}

async function handleSave() {
  if (!form.name.trim()) {
    ElMessage.warning('名称不能为空')
    return
  }
  saving.value = true
  try {
    // inherit 为 UI 辅助字段，不落库；继承时后端存 null
    const { mcp_inherit, plugin_inherit, ...rest } = form
    const payload = {
      ...rest,
      mcp_server_ids: mcp_inherit ? null : rest.mcp_server_ids,
      plugin_ids: plugin_inherit ? null : rest.plugin_ids
    }
    if (editingId.value) {
      await updatePreset(editingId.value, payload)
    } else {
      await createPreset(payload)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await loadPresets()
  } finally {
    saving.value = false
  }
}

async function handleActivate(id: string) {
  await activatePreset(id)
  ElMessage.success('已设为默认 Preset')
  await loadPresets()
}

async function handleDelete(id: string) {
  try {
    await ElMessageBox.confirm('确定删除该 Preset？已绑定该预设的会话将回退到默认预设', '提示', {
      type: 'warning'
    })
  } catch {
    return
  }
  await deletePreset(id)
  ElMessage.success('已删除')
  await loadPresets()
}

function modeLabel(mode: string): string {
  if (mode === 'aiops') return '运维'
  if (mode === 'coding') return '编程'
  if (mode === 'creator') return '创造'
  if (mode === 'plugin') return '插件'
  return '标准'
}

function modeType(mode: string): 'success' | 'warning' | 'info' | 'primary' | 'danger' {
  if (mode === 'aiops') return 'warning'
  if (mode === 'coding') return 'danger'
  if (mode === 'creator') return 'success'
  if (mode === 'plugin') return 'primary'
  return 'info'
}

function mcpLabel(p: Preset): string {
  if (p.mcp_server_ids === null) return '全部'
  if (!p.mcp_server_ids.length) return '关闭'
  return `×${p.mcp_server_ids.length}`
}

function pluginLabel(p: Preset): string {
  if (p.plugin_ids === null) return '全部'
  if (!p.plugin_ids.length) return '关闭'
  return `×${p.plugin_ids.length}`
}

function skillLabel(p: Preset): string {
  if (!p.skill_ids?.length) return '未绑定'
  return `×${p.skill_ids.length}`
}

onMounted(async () => {
  await Promise.all([loadPresets(), loadMcpServers(), loadPlugins(), loadSkills()])
})
</script>

<style scoped lang="scss">
.header-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.source-filter {
  padding: 3px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;

  :deep(.el-radio-button__inner) {
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 500;
    color: var(--app-text-2);
    background: transparent;
    border: none;
    border-radius: 7px !important;
    box-shadow: none !important;
    transition: color 0.18s ease, background 0.18s ease;
  }

  :deep(.el-radio-button__inner:hover) {
    color: #2563eb;
  }

  :deep(.el-radio-button.is-active .el-radio-button__inner) {
    color: #2563eb;
    background: var(--app-surface);
    box-shadow: 0 1px 4px rgb(15 23 42 / 10%) !important;
  }
}

.preset-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 16px;
}

@media (max-width: 720px) {
  .header-actions {
    width: 100%;
    justify-content: space-between;
  }

  .source-filter {
    flex: 1 1 auto;
  }
}

.preset-card {
  border-radius: 10px;

  &.active {
    border-color: var(--art-menu-active);
  }

  .preset-head {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
  }

  .preset-name {
    max-width: 100%;
    overflow: hidden;
    font-weight: 600;
    color: #191a23;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .preset-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    justify-content: flex-start;
    width: 100%;
    min-width: 0;

    .el-tag {
      max-width: 170px;
      overflow: hidden;
      text-overflow: ellipsis;
    }
  }

  .preset-desc {
    color: #909399;
    font-size: 13px;
    margin: 8px 0;
  }

  .preset-prompt {
    background: #f5f7fa;
    border-radius: 6px;
    padding: 8px 10px;
    font-size: 12px;
    color: #606266;
    line-height: 1.6;
    max-height: 96px;
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 4;
    -webkit-box-orient: vertical;
    white-space: pre-wrap;
  }

  .preset-actions {
    margin-top: 10px;
    display: flex;
    justify-content: flex-end;
  }
}

.form-tip {
  width: 100%;
  margin-top: 3px;
  font-size: 12px;
  color: var(--app-text-3, #909399);
  line-height: 1.5;

  &--error {
    color: #e6a23c;
  }
}

/* 编辑 Preset 对话框：留白与间距微调 */
.preset-form {
  padding-right: 4px;

  :deep(.el-form-item) {
    margin-bottom: 18px;
  }

  :deep(.el-form-item:has(.el-switch)) {
    display: flex;
    align-items: flex-start;

    .el-form-item__content {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 0 4px;
      line-height: 32px;
    }
  }

  :deep(.el-textarea__inner) {
    line-height: 1.6;
  }
}

.inherit-check {
  width: 100%;
  height: auto;
  margin-bottom: 4px;
}
</style>
