<template>
  <div class="team-view">
    <div class="team-head">
      <div class="head-text">
        <strong>多 Agent 协作</strong>
        <small>队长拆解目标、成员按依赖并行执行，最后由队长流式汇总；配置对所有预设生效</small>
      </div>
      <div class="head-actions">
        <span class="status-chip" :class="form.enabled && pluginEnabled ? 'on' : 'off'">
          <i class="status-dot" />
          {{ form.enabled && pluginEnabled ? '已开启' : '已关闭' }}
        </span>
        <el-button :icon="Refresh" circle :loading="loading" @click="load" />
      </div>
    </div>

    <fieldset class="team-body">
    <div class="team-card">
      <div class="card-row">
        <div class="card-text">
          <strong>开启多 Agent 协作</strong>
          <small>
            关闭后所有消息仍走单 Agent；开启后按下方触发方式进入团队协作。
            此开关与「插件安装」中的「多 Agent 协作」插件同步启停
          </small>
        </div>
        <el-switch v-model="form.enabled" />
      </div>
    </div>

    <!-- 协作模式：默认自动协作，编排细节收进高级设置 -->
    <div class="team-card">
      <div class="section-title">协作模式</div>
      <div class="collab-grid">
        <button
          type="button"
          class="collab-item"
          :class="{ active: collabMode === 'auto' }"
          @click="collabMode = 'auto'"
        >
          <div class="collab-icon"><el-icon><MagicStick /></el-icon></div>
          <div class="collab-text">
            <strong>自动协作（推荐）</strong>
            <small>
              系统自动拆分任务、分配成员、按依赖调度执行并由队长汇总结果，
              无需手工调参；模型规划失败时自动回退模板编排
            </small>
          </div>
        </button>
        <button
          type="button"
          class="collab-item"
          :class="{ active: collabMode === 'custom' }"
          @click="collabMode = 'custom'"
        >
          <div class="collab-icon custom"><el-icon><Setting /></el-icon></div>
          <div class="collab-text">
            <strong>自定义编排</strong>
            <small>
              手动选择规划方式（快速 / 模板 / 模型），并在高级设置中
              微调团队规模、并发、超时、质量门禁等参数
            </small>
          </div>
        </button>
      </div>
      <div v-if="collabMode === 'auto'" class="auto-hint">
        <el-icon :size="14"><MagicStick /></el-icon>
        全自动模式：系统按目标自动拆解任务、调度团队成员并汇总结果。
        如需指定成员角色、绑定模型 / 技能 / 知识库或微调编排参数，请切换到「自定义编排」。
      </div>
    </div>

    <div class="team-card">
      <div class="section-title">触发方式</div>
      <div class="trigger-grid">
        <button
          type="button"
          class="trigger-item"
          :class="{ active: form.trigger === 'command' }"
          @click="form.trigger = 'command'"
        >
          <div class="trigger-icon"><el-icon><ChatLineSquare /></el-icon></div>
          <div class="trigger-text">
            <strong>命令触发（推荐）</strong>
            <small>消息以 <code>/team</code> 或 <code>/agent-teams</code> 开头时启用，避免每条消息都拉起团队</small>
          </div>
        </button>
        <button
          type="button"
          class="trigger-item"
          :class="{ active: form.trigger === 'always' }"
          @click="form.trigger = 'always'"
        >
          <div class="trigger-icon"><el-icon><Promotion /></el-icon></div>
          <div class="trigger-text">
            <strong>每条消息自动</strong>
            <small>所有消息自动进入多 Agent 协作，适合复杂分析场景，耗时与用量会相应增加</small>
          </div>
        </button>
      </div>
    </div>

    <div v-if="collabMode === 'custom'" class="team-card">
      <div class="section-title">
        <span>团队成员</span>
        <span class="section-extra">{{ form.roles.length }}/8 · 实际参与 {{ effectiveMembers }} 个</span>
      </div>

      <el-form :model="form" label-position="left" class="team-form team-model-form">
        <el-form-item label="团队模型">
          <el-select
            v-model="form.member_model_config_id"
            clearable
            placeholder="跟随会话模型"
            style="width: 100%"
          >
            <el-option
              v-for="item in models"
              :key="item.id"
              :label="item.name"
              :value="item.id"
            >
              <span>{{ item.name }}</span>
              <span class="model-desc">{{ item.provider }} · {{ item.model }}</span>
            </el-option>
          </el-select>
          <div class="field-tip">
            角色选择「继承团队模型」时使用；留空则跟随会话模型。队长汇总同样使用该模型。
          </div>
        </el-form-item>
      </el-form>

      <!-- 角色模板 -->
      <div class="role-templates">
        <span class="role-tpl-label">一键填充：</span>
        <button
          v-for="tpl in ROLE_TEMPLATES"
          :key="tpl.name"
          type="button"
          class="role-tpl-btn"
          @click="applyRoleTemplate(tpl)"
        >
          {{ tpl.name }}
        </button>
      </div>

      <div class="role-list">
        <div v-for="(role, index) in form.roles" :key="index" class="role-card">
          <div class="role-line1">
            <span class="role-index">{{ index + 1 }}</span>
            <el-input v-model="role.name" class="role-name" maxlength="32" placeholder="角色名" />
            <el-input v-model="role.role" class="role-loc" maxlength="64" placeholder="定位（1 句话）" />
            <el-select
              v-model="role.preset_id"
              class="role-preset"
              clearable
              filterable
              placeholder="复用 Agent Preset（可选）"
              @change="onRolePresetChange(role)"
            >
              <el-option
                v-for="preset in presets"
                :key="preset.id"
                :label="preset.name"
                :value="preset.id"
              >
                <span>{{ preset.name }}</span>
                <span class="model-desc">{{ preset.mode }}</span>
              </el-option>
            </el-select>
            <el-button
              class="role-expand"
              text
              :icon="expandedRoles.includes(index) ? ArrowUp : ArrowDown"
              @click="toggleRole(index)"
            />
            <el-button
              :icon="Delete"
              circle
              text
              class="role-del"
              :disabled="form.roles.length <= 2"
              @click="removeRole(index)"
            />
          </div>
          <div class="role-line2">
            <el-select v-model="role.model_mode" class="role-model-mode">
              <el-option value="inherit" label="继承团队模型" />
              <el-option value="explicit" label="独立指定模型" />
              <el-option value="route" label="智能路由" />
            </el-select>
            <el-select
              v-if="role.model_mode === 'explicit'"
              v-model="role.model_config_id"
              class="role-model"
              clearable
              filterable
              placeholder="选择该成员使用的模型"
            >
              <el-option
                v-for="item in models"
                :key="item.id"
                :label="item.name"
                :value="item.id"
              >
                <span>{{ item.name }}</span>
                <span class="model-desc">{{ item.provider }} · {{ item.model }}</span>
              </el-option>
            </el-select>
            <span v-else class="role-model-hint">{{ modelModeHint(role.model_mode) }}</span>
            <span v-if="rolePreset(role)" class="preset-chips" :title="rolePreset(role)?.description || ''">
              <el-icon><Checked /></el-icon>
              {{ presetSummary(rolePreset(role)!) }}
            </span>
          </div>
          <div v-if="expandedRoles.includes(index)" class="role-extra">
            <el-input
              v-model="role.description"
              type="textarea"
              :rows="2"
              maxlength="256"
              resize="none"
              placeholder="职责与产出（队长规划与成员提示词都会使用；留空时复用定位）"
            />
            <div class="field-tip">
              绑定 Preset 后，该成员执行任务时应用该预设的系统提示词、技能、MCP 服务器与插件；
              未绑定则沿用当前会话的预设。模型仍按上方模式独立控制。
            </div>
          </div>
        </div>
      </div>
      <div class="role-actions">
        <el-button :icon="Plus" text :disabled="form.roles.length >= 8" @click="addRole">
          添加角色
        </el-button>
      </div>
      <div class="field-tip">
        系统按角色自动拆分与调度任务（模板编排按「第 1 位分析 → 第 2 位执行 → 其余复核」生成依赖链）。
        超出团队规模上限的角色不会参与。
      </div>
    </div>

    <div v-if="collabMode === 'custom'" class="team-card">
      <div class="section-title">编排预览</div>
      <div class="preview-row">
        <el-input
          v-model="previewGoal"
          type="textarea"
          :rows="2"
          resize="none"
          placeholder="输入一个目标，预览队长会如何拆解任务（不执行、不消耗额度）"
        />
        <div class="preview-actions">
          <el-switch
            v-model="previewUseModel"
            size="small"
            :disabled="!canUseModelPlanning"
          />
          <span class="switch-label">
            {{
              canUseModelPlanning
                ? '使用模型规划（会消耗 1 次模型调用）'
                : '当前规划方式不调用模型，预览将使用模板'
            }}
          </span>
          <el-button
            type="primary"
            plain
            :loading="previewing"
            :icon="Share"
            @click="onPreview"
          >
            预览编排
          </el-button>
        </div>
      </div>

      <transition name="fade-slide">
        <div v-if="preview" class="preview-result">
          <div class="preview-head">
            <div>
              <strong>{{ preview.team_name }}</strong>
              <span class="source-badge" :class="preview.source">
                {{ preview.source === 'model' ? '模型规划' : '模板规划' }}
              </span>
            </div>
            <span class="preview-count">
              {{ preview.members.length }} 名成员 · {{ preview.tasks.length }} 个任务
            </span>
          </div>
          <div v-if="preview.warning" class="preview-warning">
            <el-icon><WarningFilled /></el-icon>{{ preview.warning }}
          </div>
          <div class="preview-members">
            <span v-for="member in preview.members" :key="member.name" class="member-chip">
              <b>{{ member.name }}</b> {{ member.role }}
              <em v-if="member.model" class="member-model" :title="member.model_reason">
                {{ modelModeLabel(member.model_mode) }} · {{ member.model }}
              </em>
            </span>
          </div>
          <div class="preview-tasks">
            <div v-for="task in preview.tasks" :key="task.id" class="preview-task">
              <span class="task-id">{{ task.id }}</span>
              <div class="task-main">
                <strong>{{ task.subject }}</strong>
                <small>
                  负责人：{{ task.assignee }}
                  <template v-if="task.dependencies.length">
                    · 依赖：{{ task.dependencies.join('、') }}
                  </template>
                </small>
              </div>
            </div>
          </div>
        </div>
      </transition>
    </div>

    <!-- 低频参数统一收纳到高级设置：全部配置项保留，仅默认折叠；自动协作下隐藏 -->
    <el-collapse v-if="collabMode === 'custom'" v-model="advancedOpen" class="advanced-collapse">
      <el-collapse-item name="params" class="team-card adv-item">
        <template #title>
          <span class="adv-title">
            <el-icon><Setting /></el-icon>
            高级设置 · 编排参数
            <small>团队规模 / 并发 / 超时 / 场景预设</small>
          </span>
        </template>

        <!-- 场景化预设：一键填好编排参数 -->
        <div class="adv-block">
          <div class="adv-label">场景预设</div>
          <div class="preset-grid">
            <button
              v-for="preset in PRESETS"
              :key="preset.id"
              type="button"
              class="preset-item"
              :class="{ active: activePreset === preset.id }"
              @click="applyPreset(preset)"
            >
              <div class="preset-icon" :style="{ color: preset.color, background: preset.bg }">
                <el-icon><component :is="preset.icon" /></el-icon>
              </div>
              <div class="preset-body">
                <strong>{{ preset.name }}</strong>
                <small>{{ preset.desc }}</small>
                <div class="preset-meta">
                  <span>上限 {{ preset.members }} 人 · 并发 {{ preset.parallel }}</span>
                  <span>{{ preset.timeout }}s 超时</span>
                </div>
              </div>
            </button>
          </div>
        </div>

        <div class="effect-strip">
          <div class="effect-item">
            <small>实际成员</small>
            <strong>{{ effectiveMembers }} 人</strong>
          </div>
          <div class="effect-item">
            <small>并行上限</small>
            <strong>{{ form.max_parallel }} 个</strong>
          </div>
          <div class="effect-item">
            <small>本轮任务</small>
            <strong>{{ effectiveTasks }} 个</strong>
          </div>
          <div class="effect-item">
            <small>预计模型调用</small>
            <strong>≈{{ estimatedModelCalls }} 次</strong>
          </div>
          <div class="effect-item">
            <small>单任务超时</small>
            <strong>{{ form.task_timeout_s }}s</strong>
          </div>
        </div>

        <div v-if="warnRoles" class="param-warn">
          <el-icon><WarningFilled /></el-icon>
          <span>{{ warnRoles }}</span>
        </div>
        <div v-if="warnParallel" class="param-warn">
          <el-icon><WarningFilled /></el-icon>
          <span>{{ warnParallel }}</span>
        </div>

        <div class="param-list">
          <div class="param-row">
            <div class="param-head">
              <strong>团队规模上限</strong>
              <span class="param-val">{{ form.max_members }} 人 · 建议 3–5</span>
            </div>
            <el-slider v-model="form.max_members" :min="2" :max="8" :show-tooltip="false" />
            <small class="param-tip">
              最多创建几名成员，超出角色数或此上限的角色不会参与；人数越多拆解越细，耗时和用量越高。
            </small>
          </div>
          <div class="param-row">
            <div class="param-head">
              <strong>并发任务数</strong>
              <span class="param-val">最多 {{ form.max_parallel }} 个并行 · 建议 2–4</span>
            </div>
            <el-slider v-model="form.max_parallel" :min="1" :max="8" :show-tooltip="false" />
            <small class="param-tip">
              同时执行的任务数上限。有依赖的任务仍需等待前置完成；调高能缩短总耗时，但会同时占用更多模型连接。
            </small>
          </div>
          <div class="param-row">
            <div class="param-head">
              <strong>任务上限</strong>
              <span class="param-val">{{ form.max_tasks }} 个任务 · 建议 4–12</span>
            </div>
            <el-slider v-model="form.max_tasks" :min="1" :max="20" :show-tooltip="false" />
            <small class="param-tip">
              一次协作最多保留的任务数，任务越多规划与最终汇总越慢；快速模式固定为 2 个任务。
            </small>
          </div>
          <div class="param-row">
            <div class="param-head">
              <strong>单任务超时</strong>
              <span class="param-val">{{ form.task_timeout_s }} 秒 · 建议 180–600</span>
            </div>
            <el-slider
              v-model="form.task_timeout_s"
              :min="30"
              :max="1800"
              :step="30"
              :marks="TIMEOUT_MARKS"
              :show-tooltip="false"
            />
            <small class="param-tip">
              每个任务的最长执行时间。超时后该任务判定失败且不再重试，依赖它的任务自动跳过；本地大模型建议 ≥300 秒。
            </small>
          </div>
        </div>
      </el-collapse-item>

      <el-collapse-item name="planning" class="team-card adv-item">
        <template #title>
          <span class="adv-title">
            <el-icon><List /></el-icon>
            高级设置 · 规划与门禁
            <small>规划方式 / 质量门禁</small>
          </span>
        </template>
        <el-form :model="form" label-position="left" class="team-form">
          <el-form-item label="规划方式">
            <el-select v-model="form.planning_mode" style="width: 100%">
              <el-option value="auto" label="自动（模型优先，失败回退模板）" />
              <el-option value="fast" label="快速（分析→执行两步，跳过规划模型）" />
              <el-option value="model" label="仅模型规划（失败回退模板）" />
              <el-option value="template" label="仅模板规划（稳定、快速）" />
            </el-select>
            <div class="field-tip">
              「自动协作」对应自动模式：模型拆解任务，失败或缺少模型端点时回退模板；
              快速模式首次响应最快，模板模式稳定不调用模型。
            </div>
          </el-form-item>
          <el-form-item label="质量门禁">
            <div class="gate-row">
              <el-switch v-model="form.quality_gate" />
              <span class="field-tip">
                开启后模板规划按 需求分析→实现→验证→审查→集成 五阶段推进；验证或审查未通过时，
                团队结论标记为「门禁未通过」并保留完整产出，便于人工复审。
              </span>
            </div>
          </el-form-item>
        </el-form>
        <div v-if="planningHint" class="param-warn" :class="{ 'is-info': canUseModelPlanning }">
          <el-icon><InfoFilled /></el-icon>
          <span>{{ planningHint }}</span>
        </div>
      </el-collapse-item>

      <el-collapse-item name="model" class="team-card adv-item">
        <template #title>
          <span class="adv-title">
            <el-icon><Connection /></el-icon>
            高级设置 · 模型路由与故障切换
            <small>智能路由 / 主备模型</small>
          </span>
        </template>
        <el-form :model="form" label-position="left" class="team-form">
          <el-form-item label="智能路由策略">
            <el-select v-model="form.routing_strategy" style="width: 100%">
              <el-option value="quality" label="质量优先（复杂任务，优先推理能力更强的模型）" />
              <el-option value="speed" label="速度优先（快速响应，复杂任务自动提升质量）" />
              <el-option value="cost" label="成本优先（轻量模型，复杂任务自动提升质量）" />
            </el-select>
            <div class="field-tip">
              仅对「智能路由」模式的成员生效；候选来自「模型配置」列表，不硬编码模型名，选择原因会记录到执行详情。
            </div>
          </el-form-item>
          <el-form-item label="模型故障切换">
            <div class="gate-row">
              <el-switch v-model="form.failover_enabled" />
              <span class="field-tip">
                主模型出现超时、连接失败、限流、5xx 或鉴权错误时自动切换备用模型；
                已产生工具调用时不再重跑，避免副作用重复执行。
              </span>
            </div>
          </el-form-item>
          <template v-if="form.failover_enabled">
            <el-form-item label="备用模型">
              <el-select
                v-model="form.failover_model_ids"
                multiple
                filterable
                style="width: 100%"
                placeholder="按选择顺序依次尝试"
              >
                <el-option
                  v-for="item in models"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                >
                  <span>{{ item.name }}</span>
                  <span class="model-desc">{{ item.provider }} · {{ item.model }}</span>
                </el-option>
              </el-select>
              <div class="field-tip">
                按勾选顺序切换，可跨 Provider；建议至少配置 1 个不同 Provider 的备用模型。
              </div>
            </el-form-item>
            <el-form-item label="重试与超时">
              <div class="retry-row">
                <span class="retry-label">同一模型重试</span>
                <el-input-number v-model="form.failover_retries" :min="0" :max="5" size="small" />
                <span class="retry-unit">次</span>
                <span class="retry-label">单次超时</span>
                <el-input-number
                  v-model="form.failover_timeout_s"
                  :min="0"
                  :max="1800"
                  :step="30"
                  size="small"
                />
                <span class="retry-unit">秒（0 = 沿用任务超时）</span>
              </div>
            </el-form-item>
          </template>
        </el-form>
      </el-collapse-item>
    </el-collapse>

    <div class="footer-bar">
      <span class="save-tip">
        <el-icon :size="13"><InfoFilled /></el-icon>
        保存后立即生效；使用 <code>/team 目标</code> 发送消息即可触发
      </span>
      <el-button type="primary" :loading="saving" @click="onSave">保存配置</el-button>
    </div>
    </fieldset>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ArrowDown,
  ArrowUp,
  ChatLineSquare,
  Checked,
  Connection,
  Delete,
  InfoFilled,
  List,
  MagicStick,
  Plus,
  Promotion,
  Refresh,
  Setting,
  Share,
  Timer,
  WarningFilled,
  WindPower
} from '@element-plus/icons-vue'
import {
  getAgentTeamConfig,
  previewAgentTeamPlan,
  updateAgentTeamConfig
} from '@/api/agentTeams'
import { listModels } from '@/api/models'
import { listPresets } from '@/api/presets'
import type {
  AgentTeamConfig,
  AgentTeamPlanPreview,
  AgentTeamRole,
  ModelConfig,
  Preset
} from '@/types'

const PRESETS = [
  {
    id: 'light',
    name: '轻量协作',
    desc: '3 人上限，2–4 个线性任务，适合常规问答',
    icon: WindPower,
    color: '#0891b2',
    bg: 'rgb(14 165 233 / 10%)',
    members: 3,
    parallel: 2,
    max_tasks: 4,
    timeout: 180
  },
  {
    id: 'balanced',
    name: '平衡模式',
    desc: '4 人上限，支持并行任务，适合分析 + 执行',
    icon: Timer,
    color: '#5b4cf0',
    bg: 'rgb(91 76 240 / 10%)',
    members: 4,
    parallel: 3,
    max_tasks: 8,
    timeout: 300
  },
  {
    id: 'deep',
    name: '深度研究',
    desc: '6 人上限，最多 12 任务，适合调研 / 复杂问题',
    icon: Promotion,
    color: '#b45309',
    bg: 'rgb(245 158 11 / 10%)',
    members: 6,
    parallel: 4,
    max_tasks: 12,
    timeout: 480
  }
]

const ROLE_TEMPLATES = [
  {
    name: '分析·执行·审核',
    roles: [
      { name: '分析员', role: '需求分析与任务拆解', description: '梳理目标、约束与验收标准，输出清晰的任务清单' },
      { name: '执行员', role: '方案执行', description: '调用可用工具完成核心工作，产出可复用、可验证的结果' },
      { name: '审核员', role: '质量审核', description: '复核执行结果，指出风险、缺口与改进建议' }
    ]
  },
  {
    name: '需求·开发·测试·部署',
    roles: [
      { name: '产品', role: '需求梳理', description: '明确需求边界、验收标准与优先级' },
      { name: '开发', role: '编码实现', description: '按需求产出可运行的代码 / 脚本 / 配置' },
      { name: '测试', role: '验证', description: '设计测试用例，验证功能正确性与边界' },
      { name: '运维', role: '部署与上线', description: '准备部署清单、执行上线步骤并验证可用性' }
    ]
  },
  {
    name: '调研·策划·执行',
    roles: [
      { name: '调研员', role: '信息收集', description: '全面搜集相关信息、整理事实与数据' },
      { name: '策划', role: '方案设计', description: '基于调研结果设计可行方案，对比优劣' },
      { name: '执行', role: '落地实施', description: '按方案执行具体工作，产出成果' },
      { name: '总结', role: '复盘归纳', description: '梳理执行结果、总结经验与后续建议' }
    ]
  }
]

const TIMEOUT_MARKS = { 60: '1分', 300: '5分', 600: '10分', 1800: '30分' }

const form = ref<AgentTeamConfig>({
  enabled: false,
  trigger: 'command',
  max_members: 4,
  max_parallel: 2,
  max_tasks: 8,
  planning_mode: 'auto',
  task_timeout_s: 300,
  quality_gate: true,
  member_model_config_id: null,
  routing_strategy: 'quality',
  failover_enabled: false,
  failover_model_ids: [],
  failover_retries: 1,
  failover_timeout_s: 0,
  roles: []
})
const models = ref<ModelConfig[]>([])
const presets = ref<Preset[]>([])
const pluginEnabled = ref(true)
const loading = ref(false)
const saving = ref(false)
const previewing = ref(false)
const previewGoal = ref('')
const previewUseModel = ref(false)
const preview = ref<AgentTeamPlanPreview | null>(null)
/** 展开职责详情的角色行（低频编辑，默认收起） */
const expandedRoles = ref<number[]>([])
/** 高级设置折叠面板；默认全部收起 */
const advancedOpen = ref<string[]>([])

/** 协作模式只是 planning_mode 的 UI 映射：auto=自动协作，其余=自定义编排。 */
const collabMode = computed<'auto' | 'custom'>({
  get: () => (form.value.planning_mode === 'auto' ? 'auto' : 'custom'),
  set: (mode) => {
    if (mode === 'auto') {
      form.value.planning_mode = 'auto'
      ElMessage.info('已切换为自动协作：系统将自动拆分任务、调度执行并汇总结果')
    } else if (form.value.planning_mode === 'auto') {
      // 从自动切到自定义时给一个稳定的默认规划方式，可在高级设置中再调整
      form.value.planning_mode = 'template'
    }
  }
})

const activePreset = computed(() => {
  const m = form.value.max_members
  const p = form.value.max_parallel
  const t = form.value.max_tasks
  const to = form.value.task_timeout_s
  if (m === 3 && p === 2 && t === 4 && to === 180) return 'light'
  if (m === 4 && p === 3 && t === 8 && to === 300) return 'balanced'
  if (m === 6 && p === 4 && t === 12 && to === 480) return 'deep'
  return ''
})

/** 实际参与人数：受团队规模上限与角色数量同时约束。 */
const effectiveMembers = computed(() => {
  const roleCount = form.value.roles.length || 3
  return Math.min(form.value.max_members, roleCount)
})

/** 当前规划方式下这一轮预计产生的任务数（模板/快速可精确计算，模型规划按上限）。 */
const effectiveTasks = computed(() => {
  const limit = Math.max(1, form.value.max_tasks)
  if (form.value.planning_mode === 'fast') return Math.min(2, limit)
  if (form.value.planning_mode === 'template') {
    const members = effectiveMembers.value
    let planned = 2
    if (members >= 3) planned = form.value.quality_gate ? 5 : 3
    else if (members === 2) planned = form.value.quality_gate ? 3 : 2
    planned += Math.max(0, members - 3)
    return Math.min(limit, planned)
  }
  return limit
})

/** 粗略模型调用次数：规划（仅 auto/model）+ 每个任务一次 + 队长汇总一次。 */
const estimatedModelCalls = computed(() => {
  const planning = ['auto', 'model'].includes(form.value.planning_mode) ? 1 : 0
  return planning + effectiveTasks.value + 1
})

const warnRoles = computed(() =>
  form.value.roles.length > form.value.max_members
    ? `已配置 ${form.value.roles.length} 个角色，但团队规模上限为 ${form.value.max_members} 人，只有前 ${form.value.max_members} 个角色会参与协作。`
    : ''
)

const warnParallel = computed(() =>
  form.value.max_parallel > effectiveMembers.value
    ? `并发数 ${form.value.max_parallel} 高于实际成员数 ${effectiveMembers.value}，多出的并发名额基本用不上，建议不超过团队规模。`
    : ''
)

const canUseModelPlanning = computed(
  () => !['fast', 'template'].includes(form.value.planning_mode)
)

const planningHint = computed(() => {
  switch (form.value.planning_mode) {
    case 'fast':
      return '快速模式固定「分析 → 执行」2 个任务并跳过规划模型，任务上限与「使用模型规划」在运行时不生效。'
    case 'template':
      return '模板规划不调用模型，按角色顺序生成固定依赖链；预览中的「使用模型规划」不会生效。'
    case 'auto':
      return '自动协作模式优先调用模型规划，失败或缺少模型端点时自动回退模板规划。'
    default:
      return '仅模型规划：模型不可用时会回退模板，并在预览与运行状态中给出原因。'
  }
})

onMounted(async () => {
  await load()
  try {
    const res = await listModels()
    models.value = res.data
  } catch {
    /* 无模型读取权限时保持为空 */
  }
  try {
    const res = await listPresets()
    presets.value = res.data.filter((p) => p.is_active !== false)
  } catch {
    /* 无预设读取权限时保持为空 */
  }
})

async function load() {
  loading.value = true
  try {
    const res = await getAgentTeamConfig()
    form.value = normalizeForm(res.data)
    pluginEnabled.value = res.data.plugin_enabled !== false
  } finally {
    loading.value = false
  }
}

/** 兼容 0.1.0 返回：缺失的新字段补默认值，旧角色默认继承团队模型、未绑定 Preset。 */
function normalizeForm(data: AgentTeamConfig): AgentTeamConfig {
  return {
    ...data,
    routing_strategy: data.routing_strategy || 'quality',
    failover_enabled: data.failover_enabled ?? false,
    failover_model_ids: data.failover_model_ids || [],
    failover_retries: data.failover_retries ?? 1,
    failover_timeout_s: data.failover_timeout_s ?? 0,
    roles: (data.roles || []).map((role) => ({
      model_mode: 'inherit',
      model_config_id: null,
      preset_id: null,
      ...role
    }))
  }
}

function applyPreset(preset: (typeof PRESETS)[number]) {
  form.value.max_members = preset.members
  form.value.max_parallel = preset.parallel
  form.value.max_tasks = preset.max_tasks
  form.value.task_timeout_s = preset.timeout
  ElMessage.success(`已应用「${preset.name}」预设，记得保存`)
}

function applyRoleTemplate(tpl: (typeof ROLE_TEMPLATES)[number]) {
  form.value.roles = tpl.roles.map((r) => ({
    ...r,
    model_mode: 'inherit' as const,
    model_config_id: null,
    preset_id: null
  }))
  expandedRoles.value = []
  if (form.value.max_members < form.value.roles.length) {
    form.value.max_members = Math.min(form.value.roles.length, 8)
    ElMessage.info(`已将团队规模上限调整为 ${form.value.max_members} 人，以容纳该模板的全部角色`)
  }
}

function addRole() {
  if (form.value.roles.length >= 8) return
  form.value.roles.push({
    name: '',
    role: '',
    description: '',
    model_mode: 'inherit',
    model_config_id: null,
    preset_id: null
  })
}

function toggleRole(index: number) {
  const list = expandedRoles.value
  const at = list.indexOf(index)
  if (at >= 0) list.splice(at, 1)
  else list.push(index)
}

function rolePreset(role: AgentTeamRole): Preset | undefined {
  return presets.value.find((p) => p.id === role.preset_id)
}

/** 选中 Preset 后仅回填空字段，不覆盖用户已填写内容。 */
function onRolePresetChange(role: AgentTeamRole) {
  const preset = rolePreset(role)
  if (!preset) return
  if (!role.name.trim()) role.name = preset.name.slice(0, 32)
  if (!role.role.trim() && preset.description) role.role = preset.description.slice(0, 64)
  if (!role.description.trim() && preset.system_prompt) {
    role.description = `复用预设「${preset.name}」的提示词、技能与工具配置`
  }
}

function presetSummary(preset: Preset): string {
  const skills = preset.skill_ids?.length ?? 0
  const mcp = preset.mcp_server_ids?.length ?? 0
  const plugins = preset.plugin_ids?.length ?? 0
  const kb = preset.kb_dataset_id ? ' · 知识库' : ''
  return `预设已启用：技能 ${skills} · MCP ${mcp} · 插件 ${plugins}${kb}`
}

function modelModeHint(mode?: string): string {
  if (mode === 'route') return '按团队路由策略自动选择模型'
  if (mode === 'explicit') return ''
  return '使用上方「团队模型」（留空则跟随会话模型）'
}

function modelModeLabel(mode?: string): string {
  if (mode === 'explicit') return '独立模型'
  if (mode === 'route') return '智能路由'
  return '团队模型'
}

function removeRole(index: number) {
  if (form.value.roles.length <= 2) return
  form.value.roles.splice(index, 1)
  expandedRoles.value = expandedRoles.value
    .filter((i) => i !== index)
    .map((i) => (i > index ? i - 1 : i))
}

function validate(): boolean {
  if (form.value.roles.length < 2) {
    ElMessage.warning('至少保留 2 个团队角色')
    return false
  }
  const names = new Set<string>()
  for (const role of form.value.roles) {
    const name = role.name.trim()
    if (!name) {
      ElMessage.warning('角色名称不能为空')
      return false
    }
    if (names.has(name)) {
      ElMessage.warning(`角色名称重复：${name}`)
      return false
    }
    if (role.model_mode === 'explicit' && !role.model_config_id) {
      ElMessage.warning(`角色「${name}」选择了独立指定模型，请先选择具体模型`)
      return false
    }
    names.add(name)
  }
  return true
}

watch(
  () => form.value.planning_mode,
  (mode) => {
    // 快速/模板规划不调用模型，预览开关保持关闭，避免误导
    if (mode === 'fast' || mode === 'template') previewUseModel.value = false
  }
)

async function onSave() {
  if (!validate()) return
  saving.value = true
  try {
    const payload: AgentTeamConfig = {
      ...form.value,
      failover_model_ids: form.value.failover_enabled ? form.value.failover_model_ids || [] : [],
      roles: form.value.roles.map((role) => ({
        name: role.name.trim(),
        role: role.role.trim(),
        description: role.description.trim(),
        model_mode: role.model_mode || 'inherit',
        model_config_id: role.model_mode === 'explicit' ? role.model_config_id || null : null,
        preset_id: role.preset_id || null
      }))
    }
    const res = await updateAgentTeamConfig(payload)
    form.value = normalizeForm(res.data)
    pluginEnabled.value = res.data.plugin_enabled !== false
    expandedRoles.value = []
    ElMessage.success(
      res.data.enabled
        ? '多 Agent 协作已开启（插件已同步启用）'
        : '多 Agent 协作已关闭（插件已同步停用）'
    )
  } finally {
    saving.value = false
  }
}

async function onPreview() {
  const goal = previewGoal.value.trim()
  if (!goal) {
    ElMessage.warning('请先填写编排目标')
    return
  }
  previewing.value = true
  try {
    const useModel =
      previewUseModel.value && !['template', 'fast'].includes(form.value.planning_mode)
    const res = await previewAgentTeamPlan(goal, useModel)
    preview.value = res.data
  } finally {
    previewing.value = false
  }
}
</script>

<style scoped lang="scss">
.team-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.team-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.head-text {
  display: flex;
  flex-direction: column;
  gap: 3px;

  strong {
    font-size: 14px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.team-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
  padding: 0;
  margin: 0;
  border: 0;
}

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  font-size: 11.5px;
  border-radius: 999px;

  &.on {
    color: #15803d;
    background: rgb(34 197 94 / 12%);
  }

  &.off {
    color: var(--app-text-3);
    background: var(--app-surface-soft);
  }
}

.status-dot {
  width: 6px;
  height: 6px;
  background: currentColor;
  border-radius: 50%;
}

.team-card {
  padding: 14px 16px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}

.card-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.card-text {
  display: flex;
  flex-direction: column;
  gap: 3px;

  strong {
    font-size: 13px;
    color: var(--app-text-1);
  }

  small {
    font-size: 12px;
    color: var(--app-text-3);
  }
}

.section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 8px;
  margin-bottom: 12px;
  font-size: 12px;
  font-weight: 700;
  color: var(--app-text-2);
  border-bottom: 1px dashed var(--app-border);
}

.section-extra {
  font-size: 11px;
  font-weight: 400;
  color: var(--app-text-3);
}

/* ===== 协作模式 ===== */
.collab-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

.collab-item {
  display: flex;
  gap: 10px;
  padding: 12px;
  text-align: left;
  cursor: pointer;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
  transition: border-color 0.16s ease, background 0.16s ease;

  &:hover {
    border-color: var(--app-border-strong, var(--app-border));
  }

  &.active {
    background: rgb(91 76 240 / 7%);
    border-color: rgb(91 76 240 / 45%);
    box-shadow: 0 0 0 2px rgb(91 76 240 / 8%);
  }
}

.collab-icon {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: #5b4cf0;
  background: rgb(91 76 240 / 10%);
  border-radius: 8px;

  &.custom {
    color: #0f766e;
    background: rgb(13 148 136 / 10%);
  }
}

.collab-text {
  display: flex;
  flex-direction: column;
  gap: 3px;

  strong {
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    line-height: 1.5;
    color: var(--app-text-3);
  }
}

/* 自动协作模式下的轻提示 */
.auto-hint {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-top: 10px;
  padding: 8px 11px;
  font-size: 12px;
  line-height: 1.55;
  color: var(--app-text-2);
  background: rgb(91 76 240 / 6%);
  border: 1px dashed rgb(91 76 240 / 35%);
  border-radius: var(--app-radius-sm);

  .el-icon {
    flex: 0 0 auto;
    margin-top: 2px;
    color: #5b4cf0;
  }
}

/* ===== 触发方式 ===== */
.trigger-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

.trigger-item {
  display: flex;
  gap: 10px;
  padding: 12px;
  text-align: left;
  cursor: pointer;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
  transition: border-color 0.16s ease, background 0.16s ease;

  &:hover {
    border-color: var(--app-border-strong, var(--app-border));
  }

  &.active {
    background: rgb(91 76 240 / 7%);
    border-color: rgb(91 76 240 / 45%);
  }
}

.trigger-icon {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: #5b4cf0;
  background: rgb(91 76 240 / 10%);
  border-radius: 8px;
}

.trigger-text {
  display: flex;
  flex-direction: column;
  gap: 3px;

  strong {
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    line-height: 1.5;
    color: var(--app-text-3);

    code {
      padding: 1px 4px;
      font-size: 10.5px;
      background: rgb(91 76 240 / 10%);
      border-radius: 4px;
    }
  }
}

/* ===== 高级设置折叠面板 ===== */
.advanced-collapse {
  display: flex;
  flex-direction: column;
  gap: 10px;
  border: 0;

  :deep(.el-collapse-item__header) {
    height: auto;
    padding: 10px 16px;
    background: var(--app-surface);
    border: 1px solid var(--app-border);
    border-radius: var(--app-radius-sm);
  }

  :deep(.el-collapse-item__wrap) {
    background: transparent;
    border: 0;
  }

  :deep(.el-collapse-item__content) {
    padding: 12px 16px 14px;
    margin-top: -2px;
    background: var(--app-surface);
    border: 1px solid var(--app-border);
    border-top: 0;
    border-radius: 0 0 var(--app-radius-sm) var(--app-radius-sm);
  }

  :deep(.el-collapse-item.is-active .el-collapse-item__header) {
    border-radius: var(--app-radius-sm) var(--app-radius-sm) 0 0;
  }
}

.adv-item {
  margin: 0;
  padding: 0;
  border: 0;
}

.adv-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  font-weight: 700;
  color: var(--app-text-2);

  small {
    font-size: 10.5px;
    font-weight: 400;
    color: var(--app-text-3);
  }
}

.adv-block {
  margin-bottom: 12px;

  .adv-label {
    margin-bottom: 8px;
    font-size: 11px;
    font-weight: 600;
    color: var(--app-text-2);
  }
}

/* ===== 预设 ===== */
.preset-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}

.preset-item {
  display: flex;
  gap: 10px;
  padding: 11px 12px;
  text-align: left;
  cursor: pointer;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
  transition: border-color 0.16s ease, background 0.16s ease, box-shadow 0.16s ease;

  &:hover {
    border-color: var(--app-border-strong, var(--app-border));
  }

  &.active {
    background: rgb(91 76 240 / 6%);
    border-color: rgb(91 76 240 / 45%);
    box-shadow: 0 0 0 2px rgb(91 76 240 / 8%);
  }
}

.preset-icon {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  font-size: 15px;
  border-radius: 9px;
}

.preset-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 3px;
  min-width: 0;

  strong {
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    line-height: 1.45;
    color: var(--app-text-3);
  }
}

.preset-meta {
  display: flex;
  gap: 8px;
  margin-top: 2px;
  font-size: 10px;
  color: var(--app-text-3);
}

/* ===== 编排参数 ===== */
.effect-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  padding: 10px 12px;
  margin-bottom: 12px;
  background: var(--app-surface-soft);
  border-radius: var(--app-radius-sm);
}

.effect-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;

  small {
    font-size: 10.5px;
    color: var(--app-text-3);
  }

  strong {
    font-size: 13px;
    font-weight: 700;
    color: var(--app-text-1);
  }
}

.param-warn {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 7px 10px;
  margin-bottom: 10px;
  font-size: 11.5px;
  line-height: 1.5;
  color: #b45309;
  background: rgb(245 158 11 / 10%);
  border-radius: 6px;

  .el-icon {
    flex: 0 0 auto;
    margin-top: 2px;
  }

  &.is-info {
    color: #1d4ed8;
    background: rgb(59 130 246 / 9%);
  }
}

.param-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px dashed var(--app-border);
}

.param-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.param-head {
  display: flex;
  align-items: center;
  justify-content: space-between;

  strong {
    font-size: 12.5px;
    color: var(--app-text-1);
  }
}

.param-val {
  font-size: 11px;
  font-weight: 600;
  color: #5b4cf0;
}

.param-tip {
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--app-text-3);
}

.team-form {
  margin-top: 4px;

  :deep(.el-form-item) {
    margin-bottom: 12px;
  }

  :deep(.el-form-item__label) {
    font-size: 12.5px;
    color: var(--app-text-2);
  }
}

.team-model-form {
  margin: 0 0 10px;
}

.field-tip {
  margin-top: 6px;
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--app-text-3);
}

.gate-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.gate-row .field-tip {
  margin-top: 0;
}

.model-desc {
  float: right;
  margin-left: 12px;
  font-size: 11px;
  color: var(--app-text-3);
}

/* ===== 角色 ===== */
.role-templates {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 12px;
  padding: 10px 12px;
  background: var(--app-surface-soft);
  border-radius: var(--app-radius-sm);
}

.role-tpl-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--app-text-2);
}

.role-tpl-btn {
  padding: 4px 10px;
  font-size: 11px;
  cursor: pointer;
  color: #5b4cf0;
  background: rgb(91 76 240 / 8%);
  border: 1px solid rgb(91 76 240 / 30%);
  border-radius: 999px;
  transition: background 0.15s ease;

  &:hover {
    background: rgb(91 76 240 / 15%);
  }
}

.role-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.role-card {
  padding: 9px 12px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}

.role-line1 {
  display: flex;
  align-items: center;
  gap: 6px;
}

.role-index {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  font-size: 10.5px;
  font-weight: 700;
  color: #5b4cf0;
  background: rgb(91 76 240 / 10%);
  border-radius: 50%;
}

.role-name {
  flex: 0 1 130px;
  min-width: 100px;
}

.role-loc {
  flex: 1 1 160px;
  min-width: 120px;
}

.role-preset {
  flex: 1 1 190px;
  min-width: 170px;
}

.role-expand {
  flex: 0 0 auto;
  padding: 4px;
}

.role-line2 {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 7px;
  padding-left: 28px;
}

.role-model-mode {
  flex: 0 0 140px;
}

.role-model {
  flex: 0 1 220px;
  min-width: 180px;
}

.role-model-hint {
  font-size: 11px;
  color: var(--app-text-3);
}

.preset-chips {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  font-size: 10.5px;
  color: #0f766e;
  background: rgb(13 148 136 / 10%);
  border-radius: 999px;
}

.role-extra {
  margin-top: 8px;
  padding-left: 28px;
}

.retry-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.retry-label {
  font-weight: 600;
  color: var(--app-text-2);
}

.member-model {
  margin-left: 6px;
  font-size: 10.5px;
  font-style: normal;
  color: #5b4cf0;
}

.role-del {
  margin-left: 2px;
}

.role-actions {
  display: flex;
  gap: 4px;
  margin-top: 6px;
}

/* ===== 预览 ===== */
.preview-row {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.preview-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.switch-label {
  margin-right: auto;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.preview-result {
  padding: 12px;
  margin-top: 12px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}

.preview-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;

  strong {
    margin-right: 8px;
    font-size: 13px;
    color: var(--app-text-1);
  }
}

.source-badge {
  padding: 1px 8px;
  font-size: 10.5px;
  border-radius: 999px;

  &.model {
    color: #5b4cf0;
    background: rgb(91 76 240 / 10%);
  }

  &.template {
    color: #0f766e;
    background: rgb(13 148 136 / 10%);
  }
}

.preview-count {
  font-size: 11px;
  color: var(--app-text-3);
}

.preview-warning {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  margin-top: 10px;
  font-size: 11px;
  color: #b45309;
  background: rgb(245 158 11 / 10%);
  border-radius: 6px;
}

.preview-members {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.member-chip {
  padding: 2px 9px;
  font-size: 11px;
  color: var(--app-text-2);
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 999px;

  b {
    margin-right: 4px;
    color: var(--app-text-1);
  }
}

.preview-tasks {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}

.preview-task {
  display: flex;
  gap: 10px;
  padding: 8px 10px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}

.task-id {
  flex: 0 0 auto;
  padding-top: 1px;
  font-size: 11px;
  font-weight: 700;
  color: #5b4cf0;
}

.task-main {
  display: flex;
  flex-direction: column;
  gap: 2px;

  strong {
    font-size: 12px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  small {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.footer-bar {
  position: sticky;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  background: linear-gradient(180deg, transparent, var(--app-bg, #fff) 40%);
}

.save-tip {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  color: var(--app-text-3);

  code {
    padding: 1px 5px;
    background: var(--app-surface-soft);
    border-radius: 4px;
  }
}

.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.fade-slide-enter-from,
.fade-slide-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

@media (max-width: 720px) {
  .collab-grid,
  .trigger-grid,
  .preset-grid {
    grid-template-columns: 1fr;
  }

  .effect-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .role-line1 {
    flex-wrap: wrap;
  }

  .role-name,
  .role-loc,
  .role-preset {
    flex: 1 1 100%;
  }

  .role-model-mode,
  .role-model {
    flex: 1 1 100%;
  }

  .role-line2,
  .role-extra {
    padding-left: 0;
  }
}
</style>
