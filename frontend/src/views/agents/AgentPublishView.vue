<template>
  <div v-loading="loading" class="page-container publish-page">
    <template v-if="agent">
      <!-- 顶部信息 -->
      <section class="publish-head">
        <div class="ph-main">
          <span class="ph-avatar">{{ appearance.icon || '🤖' }}</span>
          <div class="ph-text">
            <div class="ph-title-row">
              <h2>{{ agent.name }}</h2>
              <el-tag size="small" :type="agent.enabled ? 'success' : 'info'" effect="light">
                {{ agent.enabled ? '已发布' : '已停用' }}
              </el-tag>
              <el-tag size="small" effect="plain">{{ agent.agent_id }}</el-tag>
            </div>
            <p>{{ agent.description || '暂无描述' }}</p>
            <div class="ph-meta">
              <span>预设：{{ agent.preset_name || '—' }}</span>
              <span>模式：{{ modeLabel(agent.preset_mode) }}</span>
              <span v-if="agent.preset_kb_name">知识库：{{ agent.preset_kb_name }}</span>
              <span>累计调用：{{ agent.call_count }} 次</span>
            </div>
          </div>
        </div>
        <div class="ph-actions">
          <el-button @click="router.push('/agents')">返回工坊</el-button>
          <el-switch
            v-model="enabled"
            active-text="对外可用"
            inline-prompt
            @change="toggleEnabled"
          />
        </div>
      </section>

      <!-- 版本与灰度 -->
      <section class="version-strip">
        <div class="vs-left">
          <el-icon><Files /></el-icon>
          <strong>版本发布</strong>
          <small>保存配置快照后可回滚，或按比例把新版本灰度给部分会话</small>
        </div>
        <div class="vs-right">
          <el-select
            v-model="versionId"
            class="vs-select"
            size="small"
            placeholder="选择版本"
          >
            <el-option
              v-for="item in versions"
              :key="item.id"
              :label="`${item.label} · ${fmtShort(item.created_at)}`"
              :value="item.id"
            />
          </el-select>
          <el-button class="vs-btn" size="small" :loading="versionBusy" @click="saveVersion">
            <el-icon><DocumentAdd /></el-icon>保存版本
          </el-button>
          <el-button
            class="vs-btn"
            size="small"
            :disabled="!versionId"
            @click="rollbackToVersion"
          >
            <el-icon><RefreshLeft /></el-icon>回滚
          </el-button>
          <el-popover placement="bottom-end" :width="300" trigger="click">
            <template #reference>
              <el-button class="vs-btn vs-btn--canary" size="small">
                <el-icon><Promotion /></el-icon>灰度发布
              </el-button>
            </template>
            <div class="canary-panel">
              <p class="canary-tip">仅对新建会话生效，按比例路由到灰度版本。</p>
              <el-select
                v-model="canaryVersionId"
                size="small"
                clearable
                placeholder="选择灰度版本"
                style="width: 100%"
              >
                <el-option
                  v-for="item in versions"
                  :key="item.id"
                  :label="item.label"
                  :value="item.id"
                />
              </el-select>
              <div class="canary-slider">
                <span>流量</span>
                <el-slider v-model="canaryPercent" :min="0" :max="100" size="small" />
                <b>{{ canaryPercent }}%</b>
              </div>
              <el-button class="canary-apply" type="primary" size="small" @click="applyCanary">
                应用灰度
              </el-button>
              <p v-if="agent?.canary_version_id" class="canary-active">
                当前灰度：{{ versionLabel(agent.canary_version_id) }} · {{ agent.canary_percent }}%
              </p>
            </div>
          </el-popover>
        </div>
      </section>

      <section class="publish-body">
        <el-tabs v-model="tab" class="publish-tabs">
          <!-- ---------------------------------------------------- API 调用 -->
          <el-tab-pane name="api">
            <template #label>
              <span class="tab-label"><el-icon><Link /></el-icon> API 调用</span>
            </template>

            <div class="cred-grid">
              <div class="cred-card">
                <span class="cred-label">Agent ID</span>
                <div class="cred-value mono">{{ agent.agent_id }}</div>
                <button class="copy-link" @click="copy(agent.agent_id)">复制</button>
              </div>
              <div class="cred-card">
                <span class="cred-label">API Base URL</span>
                <div class="cred-value mono">{{ baseUrl }}/api/public</div>
                <button class="copy-link" @click="copy(`${baseUrl}/api/public`)">复制</button>
              </div>
              <div class="cred-card cred-card--key">
                <span class="cred-label">API Key</span>
                <div class="cred-value mono">
                  {{ keyVisible ? agent.api_key : mask(agent.api_key) }}
                </div>
                <div class="cred-actions">
                  <button class="copy-link" @click="keyVisible = !keyVisible">
                    {{ keyVisible ? '隐藏' : '显示' }}
                  </button>
                  <button class="copy-link" @click="copy(agent.api_key)">复制</button>
                  <button class="copy-link danger" @click="rotate('api')">重新生成</button>
                </div>
              </div>
            </div>

            <el-alert
              class="api-alert"
              type="info"
              show-icon
              :closable="false"
              title="凭证只用于该智能体，无法访问平台管理接口；泄露后可随时重新生成使旧 Key 立即失效。"
            />

            <div class="rate-card">
              <div class="rate-info">
                <strong>限流保护</strong>
                <small>按来源 IP 限制每分钟请求数，防止恶意刷 Token 造成费用失控。</small>
              </div>
              <div class="rate-control">
                <el-input-number
                  v-model="rateLimit"
                  :min="0"
                  :max="10000"
                  :step="10"
                  size="small"
                />
                <span>次 / 分钟 / IP</span>
                <em v-if="!rateLimit">0 表示不限制</em>
                <el-button size="small" type="primary" :loading="savingRate" @click="saveRateLimit">
                  保存
                </el-button>
              </div>
            </div>

            <div class="rate-card">
              <div class="rate-info">
                <strong>运行权限</strong>
                <small>
                  控制对外智能体可执行的操作。工作区写入允许生成文档与文件，仍会拦截删除、终端等高风险操作。
                </small>
              </div>
              <div class="rate-control">
                <el-select v-model="accessMode" size="small" style="width: 150px">
                  <el-option label="只读" value="readonly" />
                  <el-option label="工作区写入" value="workspace" />
                  <el-option label="完全访问" value="full" />
                </el-select>
                <el-button
                  size="small"
                  type="primary"
                  :loading="savingAccess"
                  @click="saveAccessMode"
                >
                  保存
                </el-button>
              </div>
            </div>

            <div class="code-section">
              <div class="code-head">
                <div class="seg">
                  <button
                    v-for="item in languages"
                    :key="item.key"
                    class="seg-btn"
                    :class="{ active: lang === item.key }"
                    @click="lang = item.key"
                  >
                    {{ item.label }}
                  </button>
                </div>
                <div class="code-options">
                  <span class="opt-label">流式输出</span>
                  <el-switch v-model="streamMode" size="small" />
                  <el-tag size="small" effect="plain">{{ streamMode ? 'SSE' : 'JSON' }}</el-tag>
                </div>
              </div>
              <CodePanel :code="codeSnippet" :language="lang" :label="langLabel" />
            </div>
          </el-tab-pane>

          <!-- ---------------------------------------------------- 网页嵌入 -->
          <el-tab-pane name="embed">
            <template #label>
              <span class="tab-label"><el-icon><Monitor /></el-icon> 网页嵌入</span>
            </template>

            <div class="embed-grid">
              <div class="embed-left">
                <div class="section-title">
                  <h3>嵌入代码</h3>
                  <p>把下面代码放到任意网站 &lt;/body&gt; 前，右下角会出现 AI 悬浮助手。</p>
                </div>
                <CodePanel :code="embedSnippet" language="html" label="HTML" />

                <div class="embed-options">
                  <div class="opt-item">
                    <span>悬浮位置</span>
                    <el-select
                      v-model="appearance.position"
                      size="small"
                      style="width: 120px"
                      @change="reloadPreview"
                    >
                      <el-option label="右下角" value="bottom-right" />
                      <el-option label="左下角" value="bottom-left" />
                    </el-select>
                  </div>
                  <div class="opt-item">
                    <span>主题色</span>
                    <el-color-picker v-model="appearance.theme_color" size="small" />
                  </div>
                  <div class="opt-item">
                    <span>自动展开</span>
                    <el-switch v-model="embedAutoOpen" size="small" />
                  </div>
                </div>

                <el-collapse class="embed-advanced">
                  <el-collapse-item name="user">
                    <template #title>
                      <span class="advanced-title">高级：传入用户信息实现个性化问答</span>
                    </template>
                    <p class="advanced-tip">
                      在脚本上增加 data-user-id / data-user-name，助手会结合用户身份回答（也可用
                      WeftrixWidget.open() 手动唤起）。
                    </p>
                    <CodePanel :code="userSnippet" language="html" label="HTML" />
                  </el-collapse-item>
                </el-collapse>

                <div class="embed-token">
                  <div>
                    <span class="cred-label">Widget Token（浏览器端专用）</span>
                    <div class="mono token-text">{{ widgetVisible ? agent.widget_token : mask(agent.widget_token) }}</div>
                  </div>
                  <div class="cred-actions">
                    <button class="copy-link" @click="widgetVisible = !widgetVisible">
                      {{ widgetVisible ? '隐藏' : '显示' }}
                    </button>
                    <button class="copy-link" @click="copy(agent.widget_token)">复制</button>
                    <button class="copy-link danger" @click="rotate('widget')">重新生成</button>
                  </div>
                </div>

                <div class="section-title section-title--mt">
                  <h3>安全控制</h3>
                  <p>域名白名单为空时不限制来源；填写后仅允许列出的站点加载该助手。</p>
                </div>
                <div class="origin-box">
                  <el-input
                    v-model="originsText"
                    type="textarea"
                    :rows="4"
                    placeholder="每行一个域名，例如：&#10;https://ops.example.com&#10;https://portal.example.com"
                  />
                  <div class="origin-foot">
                    <span>
                      共 {{ originList.length }} 个来源
                      <button class="copy-link" @click="fillCurrentOrigin">填入当前域名</button>
                    </span>
                    <el-button size="small" type="primary" :loading="savingOrigins" @click="saveOrigins">
                      保存白名单
                    </el-button>
                  </div>
                  <p class="origin-tip">
                    可直接填写域名（如 ops.example.com），保存时自动补全 https://；仅允许列出的站点加载助手。
                  </p>
                </div>
                <div class="danger-zone">
                  <div>
                    <strong>吊销发布</strong>
                    <small>删除发布凭证并下线该智能体，底层 Agent 预设保留</small>
                  </div>
                  <el-button size="small" type="danger" plain @click="revoke">吊销</el-button>
                </div>
              </div>

              <div class="embed-right">
                <div class="preview-head">
                  <span>实时预览</span>
                  <div class="preview-tools">
                    <el-radio-group v-model="device" size="small">
                      <el-radio-button value="pc">PC</el-radio-button>
                      <el-radio-button value="tablet">平板</el-radio-button>
                      <el-radio-button value="mobile">手机</el-radio-button>
                    </el-radio-group>
                    <el-radio-group v-model="previewTheme" size="small">
                      <el-radio-button value="light">浅色</el-radio-button>
                      <el-radio-button value="dark">深色</el-radio-button>
                    </el-radio-group>
                  </div>
                </div>
                <div class="widget-preview" :class="[`device-${device}`, `theme-${previewTheme}`]">
                  <div class="browser-bar">
                    <i /><i /><i />
                    <span>https://your-site.com</span>
                  </div>
                  <div class="browser-body">
                    <div class="mock-lines"><span /><span /><span /><span /></div>
                    <iframe
                      :key="previewKey"
                      :src="previewUrl"
                      title="悬浮助手预览"
                      class="preview-frame"
                    />
                  </div>
                </div>
                <p class="preview-tip">预览使用真实 Embed 页面与公开接口，可直接对话验证。</p>
              </div>
            </div>
          </el-tab-pane>

          <!-- ---------------------------------------------------- 外观配置 -->
          <el-tab-pane name="appearance">
            <template #label>
              <span class="tab-label"><el-icon><Brush /></el-icon> 外观配置</span>
            </template>

            <div class="appearance-grid">
              <div class="appearance-form">
                <el-form label-position="top">
                  <el-row :gutter="14">
                    <el-col :span="12">
                      <el-form-item label="助手名称">
                        <el-input v-model="appearance.assistant_name" maxlength="20" />
                      </el-form-item>
                    </el-col>
                    <el-col :span="12">
                      <el-form-item label="副标题">
                        <el-input v-model="appearance.subtitle" maxlength="30" />
                      </el-form-item>
                    </el-col>
                  </el-row>
                  <el-form-item label="欢迎语">
                    <el-input v-model="appearance.welcome" type="textarea" :rows="2" maxlength="120" />
                  </el-form-item>

                  <el-form-item label="主题颜色">
                    <div class="color-row">
                      <el-color-picker v-model="appearance.theme_color" />
                      <div class="swatches">
                        <button
                          v-for="color in swatches"
                          :key="color"
                          type="button"
                          class="swatch"
                          :style="{ background: color }"
                          :class="{ active: appearance.theme_color === color }"
                          @click="appearance.theme_color = color"
                        />
                      </div>
                      <el-input v-model="appearance.theme_color" class="color-input" />
                    </div>
                  </el-form-item>

                  <el-row :gutter="14">
                    <el-col :span="12">
                      <el-form-item label="悬浮图标">
                        <div class="icon-row">
                          <button
                            v-for="icon in iconOptions"
                            :key="icon"
                            type="button"
                            class="icon-chip"
                            :class="{ active: appearance.icon === icon }"
                            @click="appearance.icon = icon"
                          >
                            {{ icon }}
                          </button>
                          <el-input v-model="appearance.icon" class="icon-input" maxlength="4" />
                        </div>
                      </el-form-item>
                    </el-col>
                    <el-col :span="12">
                      <el-form-item label="头像图片 URL（可选，优先于图标）">
                        <el-input v-model="avatarUrl" placeholder="https://.../avatar.png" />
                      </el-form-item>
                    </el-col>
                  </el-row>

                  <el-row :gutter="14">
                    <el-col :span="8">
                      <el-form-item label="窗口宽度">
                        <el-input-number v-model="panelWidth" :min="300" :max="560" :step="8" />
                      </el-form-item>
                    </el-col>
                    <el-col :span="8">
                      <el-form-item label="窗口高度">
                        <el-input-number v-model="panelHeight" :min="420" :max="860" :step="10" />
                      </el-form-item>
                    </el-col>
                    <el-col :span="8">
                      <el-form-item label="悬浮位置">
                        <el-radio-group v-model="panelPosition">
                          <el-radio-button value="bottom-right">右下</el-radio-button>
                          <el-radio-button value="bottom-left">左下</el-radio-button>
                        </el-radio-group>
                      </el-form-item>
                    </el-col>
                  </el-row>
                </el-form>

                <div class="form-actions">
                  <el-button type="primary" :loading="savingAppearance" @click="saveAppearance">
                    保存外观配置
                  </el-button>
                  <span class="form-tip">保存后所有已嵌入站点自动生效</span>
                </div>
              </div>

              <div class="appearance-preview">
                <div class="preview-head">
                  <span>效果预览</span>
                  <el-tag size="small" effect="plain">实时</el-tag>
                </div>
                <div class="widget-preview">
                  <div class="browser-bar">
                    <i /><i /><i />
                    <span>https://your-site.com</span>
                  </div>
                  <div class="browser-body">
                    <div class="mock-lines"><span /><span /><span /><span /></div>
                    <iframe
                      :key="previewKey"
                      :src="previewUrl"
                      title="外观预览"
                      class="preview-frame"
                    />
                  </div>
                </div>
              </div>
            </div>
          </el-tab-pane>

          <!-- ---------------------------------------------------- 调用统计 -->
          <el-tab-pane name="stats">
            <template #label>
              <span class="tab-label"><el-icon><DataLine /></el-icon> 调用统计</span>
            </template>

            <div class="stat-cards">
              <div class="stat-card">
                <span>累计调用</span>
                <strong>{{ stats?.call_count ?? 0 }}</strong>
                <small>API + Widget 总请求</small>
              </div>
              <div class="stat-card">
                <span>有效对话</span>
                <strong>{{ stats?.message_count ?? 0 }}</strong>
                <small>成功返回回答的消息</small>
              </div>
              <div class="stat-card">
                <span>今日调用</span>
                <strong>{{ stats?.today_calls ?? 0 }}</strong>
                <small>UTC 自然日</small>
              </div>
              <div class="stat-card">
                <span>成功率</span>
                <strong>{{ stats?.success_rate ?? 0 }}%</strong>
                <small>近 7 天调用</small>
              </div>
              <div class="stat-card">
                <span>Token 消耗</span>
                <strong>{{ formatTokens(stats?.total_tokens ?? 0) }}</strong>
                <small>近 7 天累计</small>
              </div>
              <div class="stat-card">
                <span>平均响应延迟</span>
                <strong>{{ stats?.avg_latency_ms ?? 0 }}<em>ms</em></strong>
                <small>近 7 天成功调用</small>
              </div>
            </div>

            <div class="insight-grid">
              <div class="insight-card">
                <span>用户满意度</span>
                <strong>{{ stats?.satisfaction_rate ?? 0 }}%</strong>
                <small>
                  👍 {{ stats?.feedback_up ?? 0 }} · 👎 {{ stats?.feedback_down ?? 0 }}
                </small>
              </div>
              <div class="insight-card insight-card--wide">
                <span>高频提问 TOP3（近 7 天）</span>
                <ol v-if="stats?.top_questions?.length" class="top-questions">
                  <li v-for="(item, index) in stats.top_questions" :key="`${index}-${item}`">
                    {{ item }}
                  </li>
                </ol>
                <small v-else>暂无足够的对话数据，产生调用后自动汇总。</small>
              </div>
            </div>

            <div class="chart-card">
              <div class="chart-head">
                <h3>近 7 天调用趋势</h3>
                <div class="chart-tools">
                  <el-radio-group v-model="chartMetric" size="small">
                    <el-radio-button value="tokens">Token</el-radio-button>
                    <el-radio-button value="latency">平均延迟</el-radio-button>
                  </el-radio-group>
                  <span>{{ stats?.last_used_at ? `最近调用 ${formatTime(stats.last_used_at)}` : '暂无调用' }}</span>
                </div>
              </div>
              <div class="dual-chart">
                <div class="axis-right">
                  {{ chartAxisMax }}
                  <i>{{ chartMetric === 'tokens' ? 'tokens' : 'ms' }}</i>
                </div>
                <div class="bars">
                  <div
                    v-for="(item, index) in stats?.series || []"
                    :key="item.date"
                    class="bar-col clickable"
                    :class="{
                      active: activeTrend === index,
                      'tip-left': index === 0,
                      'tip-right': index === (stats?.series?.length || 0) - 1
                    }"
                    tabindex="0"
                    :aria-label="`${item.date}：调用 ${item.total} 次，Token ${item.tokens}，平均延迟 ${item.avg_latency_ms} 毫秒`"
                    @mouseenter="activeTrend = index"
                    @mouseleave="activeTrend = null"
                    @focus="activeTrend = index"
                    @blur="activeTrend = null"
                    @click="openCalls(item.date)"
                  >
                    <transition name="tip">
                      <div v-if="activeTrend === index" class="trend-tip" role="tooltip">
                        <div class="tip-date">{{ item.date }}</div>
                        <div class="tip-row">
                          <span>调用总数</span>
                          <strong>{{ formatExact(item.total) }}</strong>
                        </div>
                        <div class="tip-row">
                          <span>成功 / 失败</span>
                          <strong>
                            <i class="ok">{{ item.success }}</i> /
                            <i class="bad">{{ item.failed }}</i>
                          </strong>
                        </div>
                        <div class="tip-row">
                          <span>Token 消耗</span>
                          <strong>{{ formatExact(item.tokens) }}</strong>
                        </div>
                        <div class="tip-row">
                          <span>平均延迟</span>
                          <strong>{{ formatExact(item.avg_latency_ms) }} ms</strong>
                        </div>
                        <div class="tip-action">点击查看当日明细</div>
                      </div>
                    </transition>
                    <div class="bar-stack">
                      <div
                        class="bar success"
                        :style="{ height: `${barHeight(item.success)}%` }"
                      />
                      <div
                        class="bar failed"
                        :style="{ height: `${barHeight(item.failed)}%` }"
                      />
                    </div>
                    <span class="bar-value">{{ item.total }}</span>
                    <span class="bar-date">{{ item.date.slice(5) }}</span>
                  </div>
                  <svg class="trend-line" viewBox="0 0 100 100" preserveAspectRatio="none">
                    <polyline
                      :points="chartPoints"
                      fill="none"
                      stroke="#7c3aed"
                      stroke-width="2"
                      vector-effect="non-scaling-stroke"
                    />
                    <circle
                      v-for="(point, index) in chartDots"
                      :key="index"
                      :cx="point.x"
                      :cy="point.y"
                      r="2"
                      fill="#fff"
                      stroke="#7c3aed"
                      stroke-width="1.6"
                      vector-effect="non-scaling-stroke"
                    />
                  </svg>
                </div>
              </div>
              <div class="chart-legend">
                <span><i class="dot success" /> 成功</span>
                <span><i class="dot failed" /> 失败</span>
                <span><i class="dot line" /> {{ chartMetric === 'tokens' ? 'Token 消耗' : '平均延迟' }}</span>
                <span class="legend-hint">点击某天查看调用明细</span>
              </div>
            </div>

            <el-drawer
              v-model="callsOpen"
              :title="`${callsDate} 调用明细`"
              size="580px"
              append-to-body
            >
              <div v-loading="callsLoading" class="calls-body">
                <el-table :data="callRows" size="small" empty-text="当天暂无调用记录">
                  <el-table-column label="时间" width="82">
                    <template #default="{ row }">{{ fmtClock(row.created_at) }}</template>
                  </el-table-column>
                  <el-table-column label="通道" width="72">
                    <template #default="{ row }">
                      <el-tag size="small" :type="row.channel === 'widget' ? 'warning' : 'success'">
                        {{ row.channel === 'widget' ? 'Widget' : 'API' }}
                      </el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column prop="question" label="用户问题" min-width="160" show-overflow-tooltip />
                  <el-table-column prop="tokens" label="Token" width="66" />
                  <el-table-column label="耗时" width="78">
                    <template #default="{ row }">{{ row.latency_ms }} ms</template>
                  </el-table-column>
                  <el-table-column label="状态" width="66">
                    <template #default="{ row }">
                      <span :class="row.status === 'ok' ? 'call-ok' : 'call-bad'">
                        {{ row.status === 'ok' ? '成功' : '失败' }}
                      </span>
                    </template>
                  </el-table-column>
                </el-table>
              </div>
            </el-drawer>

            <div class="endpoint-card">
              <h3>调用端点</h3>
              <div class="endpoint-row">
                <el-tag size="small" type="success" effect="dark">POST</el-tag>
                <code>{{ baseUrl }}/api/public/agents/{{ agent?.agent_id }}/chat</code>
              </div>
              <div class="endpoint-row">
                <el-tag size="small" effect="plain">GET</el-tag>
                <code>{{ baseUrl }}/api/public/agents/{{ agent?.agent_id }}/config</code>
              </div>
              <p class="endpoint-tip">
                POST 请求头需携带 <code>Authorization: Bearer &lt;API Key&gt;</code>；Widget 使用
                <code>?token=&lt;Widget Token&gt;</code>。
              </p>
            </div>
          </el-tab-pane>
        </el-tabs>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Brush,
  DataLine,
  DocumentAdd,
  Files,
  Link,
  Monitor,
  Promotion,
  RefreshLeft
} from '@element-plus/icons-vue'
import CodePanel from '@/components/CodePanel.vue'
import {
  createAgentVersion,
  deleteAgent,
  getAgent,
  getAgentStats,
  listAgentCalls,
  listAgentVersions,
  rollbackAgentVersion,
  rotateAgentKey,
  setAgentCanary,
  updateAgent,
  type AgentAppearance,
  type AgentCallItem,
  type AgentDeployment,
  type AgentStats,
  type AgentVersion
} from '@/api/agents'

const route = useRoute()
const router = useRouter()
const agentId = String(route.params.agentId || '')

const agent = ref<AgentDeployment | null>(null)
const stats = ref<AgentStats | null>(null)
const loading = ref(true)
const tab = ref('api')
const lang = ref<'python' | 'javascript' | 'java' | 'go' | 'curl'>('python')
const streamMode = ref(true)
const keyVisible = ref(false)
const widgetVisible = ref(false)
const savingOrigins = ref(false)
const savingAppearance = ref(false)
const originsText = ref('')
const enabled = ref(true)
const previewKey = ref(0)
const versions = ref<AgentVersion[]>([])
const versionId = ref('')
const canaryVersionId = ref('')
const canaryPercent = ref(10)
const versionBusy = ref(false)
const rateLimit = ref(0)
const accessMode = ref<'readonly' | 'workspace' | 'full'>('workspace')
const savingAccess = ref(false)
const savingRate = ref(false)
const device = ref<'pc' | 'tablet' | 'mobile'>('pc')
const previewTheme = ref<'light' | 'dark'>('light')
const embedAutoOpen = ref(false)
const chartMetric = ref<'tokens' | 'latency'>('tokens')
const activeTrend = ref<number | null>(null)
const callsOpen = ref(false)
const callsDate = ref('')
const callsLoading = ref(false)
const callRows = ref<AgentCallItem[]>([])

const appearance = reactive<AgentAppearance>({
  assistant_name: '',
  subtitle: 'AI 智能助手',
  welcome: '你好，我是你的专属智能助手，有什么可以帮你？',
  theme_color: '#3b82f6',
  avatar: '',
  icon: '🤖',
  position: 'bottom-right',
  width: 384,
  height: 600
})

const languages = [
  { key: 'python' as const, label: 'Python' },
  { key: 'javascript' as const, label: 'JavaScript' },
  { key: 'java' as const, label: 'Java' },
  { key: 'go' as const, label: 'Go' },
  { key: 'curl' as const, label: 'cURL' }
]

// 模板中直接对 reactive 深层字段做 v-model 时，类型检查会误判，
// 这里用可写 computed 统一收口外观字段的双向绑定。
const avatarUrl = computed({
  get: () => appearance.avatar,
  set: (value: string) => (appearance.avatar = value)
})
const panelWidth = computed({
  get: () => appearance.width,
  set: (value: number | undefined) => (appearance.width = value || 384)
})
const panelHeight = computed({
  get: () => appearance.height,
  set: (value: number | undefined) => (appearance.height = value || 600)
})
const panelPosition = computed({
  get: () => appearance.position,
  set: (value: 'bottom-right' | 'bottom-left') => (appearance.position = value)
})
const swatches = ['#3b82f6', '#2563eb', '#7c3aed', '#0ea5e9', '#10b981', '#f59e0b', '#ef4444', '#111827']
const iconOptions = ['🤖', '🛠️', '💬', '📊', '🧠', '⚡', '🔍']

const baseUrl = window.location.origin
const apiUrl = computed(
  () => `${baseUrl}/api/public/agents/${agent.value?.agent_id || agentId}/chat`
)
const langLabel = computed(
  () => languages.find((item) => item.key === lang.value)?.label || 'Code'
)
const originList = computed(() =>
  originsText.value
    .split('\n')
    .map((item) => item.trim())
    .filter(Boolean)
)
const previewUrl = computed(() => {
  if (!agent.value) return 'about:blank'
  const params = new URLSearchParams({
    agent: agent.value.agent_id,
    token: agent.value.widget_token,
    position: appearance.position,
    theme: previewTheme.value,
    preview: '1'
  })
  return `${baseUrl}/embed?${params.toString()}`
})

const codeSnippet = computed(() => {
  const key = agent.value?.api_key || 'YOUR_API_KEY'
  const url = apiUrl.value
  const message = '帮我检查一下今天的告警情况'
  if (lang.value === 'python') {
    if (streamMode.value) {
      return `import json
import requests

API_URL = "${url}"
API_KEY = "${key}"

resp = requests.post(
    API_URL,
    headers={"Authorization": f"Bearer {API_KEY}"},
    json={"message": "${message}", "stream": True},
    stream=True,
)
resp.raise_for_status()

for raw in resp.iter_lines():
    if not raw:
        continue
    line = raw.decode("utf-8")
    if not line.startswith("data: "):
        continue
    data = json.loads(line[6:])
    if "text" in data:
        print(data["text"], end="", flush=True)
    elif "content" in data:
        print("\\n--- done ---")`
    }
    return `import requests

API_URL = "${url}"
API_KEY = "${key}"

resp = requests.post(
    API_URL,
    headers={"Authorization": f"Bearer {API_KEY}"},
    json={"message": "${message}", "stream": False},
    timeout=300,
)
resp.raise_for_status()
data = resp.json()
print(data["content"])
print("session_id:", data["session_id"])`
  }
  if (lang.value === 'javascript') {
    if (streamMode.value) {
      return `const API_URL = "${url}";
const API_KEY = "${key}";

const res = await fetch(API_URL, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    Authorization: \`Bearer \${API_KEY}\`,
  },
  body: JSON.stringify({
    message: "${message}",
    stream: true,
  }),
});

const reader = res.body.getReader();
const decoder = new TextDecoder();
let buffer = "";

while (true) {
  const { value, done } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });
  const parts = buffer.split("\\n\\n");
  buffer = parts.pop();
  for (const part of parts) {
    const line = part.split("\\n").find((l) => l.startsWith("data: "));
    if (!line) continue;
    const data = JSON.parse(line.slice(6));
    if (data.text) process.stdout.write(data.text);
    if (data.content) console.log("\\n--- done ---");
  }
}`
    }
    return `const API_URL = "${url}";
const API_KEY = "${key}";

const res = await fetch(API_URL, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    Authorization: \`Bearer \${API_KEY}\`,
  },
  body: JSON.stringify({ message: "${message}", stream: false }),
});

const data = await res.json();
console.log(data.content);
console.log("session_id:", data.session_id);`
  }
  if (lang.value === 'java') {
    if (streamMode.value) {
      return `import com.google.gson.Gson;
import com.google.gson.JsonObject;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.stream.Stream;

public class AgentChatStream {
    public static void main(String[] args) throws Exception {
        String apiUrl = "${url}";
        String apiKey = "${key}";
        String body = "{\\"message\\": \\"${message}\\", \\"stream\\": true}";

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(30))
                .build();
        HttpRequest request = HttpRequest.newBuilder(URI.create(apiUrl))
                .header("Authorization", "Bearer " + apiKey)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body))
                .build();

        HttpResponse<Stream<String>> response = client.send(
                request, HttpResponse.BodyHandlers.ofLines()
        );
        response.body()
                .filter(line -> line.startsWith("data: "))
                .forEach(line -> {
                    JsonObject data = new Gson().fromJson(line.substring(6), JsonObject.class);
                    if (data.has("text")) {
                        System.out.print(data.get("text").getAsString());
                        System.out.flush();
                    } else if (data.has("content")) {
                        System.out.println("\\n--- done ---");
                    }
                });
    }
}`
    }
    return `// 依赖: com.google.code.gson:gson
import com.google.gson.Gson;
import com.google.gson.JsonObject;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;

public class AgentChat {
    public static void main(String[] args) throws Exception {
        String apiUrl = "${url}";
        String apiKey = "${key}";
        String body = "{\\"message\\": \\"${message}\\", \\"stream\\": false}";

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(30))
                .build();
        HttpRequest request = HttpRequest.newBuilder(URI.create(apiUrl))
                .header("Authorization", "Bearer " + apiKey)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body))
                .build();

        HttpResponse<String> response = client.send(
                request, HttpResponse.BodyHandlers.ofString()
        );
        JsonObject data = new Gson().fromJson(response.body(), JsonObject.class);
        System.out.println(data.get("content").getAsString());
        System.out.println("session_id: " + data.get("session_id").getAsString());
    }
}`
  }
  if (lang.value === 'go') {
    if (streamMode.value) {
      return `package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"time"
)

func main() {
	apiURL := "${url}"
	apiKey := "${key}"

	payload, _ := json.Marshal(map[string]any{
		"message": "${message}",
		"stream":  true,
	})
	req, _ := http.NewRequest("POST", apiURL, bytes.NewReader(payload))
	req.Header.Set("Authorization", "Bearer "+apiKey)
	req.Header.Set("Content-Type", "application/json")

	client := &http.Client{Timeout: 300 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		panic(err)
	}
	defer resp.Body.Close()

	scanner := bufio.NewScanner(resp.Body)
	scanner.Buffer(make([]byte, 64*1024), 1024*1024)
	for scanner.Scan() {
		line := scanner.Text()
		if !strings.HasPrefix(line, "data: ") {
			continue
		}
		var data map[string]any
		if err := json.Unmarshal([]byte(strings.TrimPrefix(line, "data: ")), &data); err != nil {
			continue
		}
		if text, ok := data["text"].(string); ok {
			fmt.Print(text)
		} else if _, ok := data["content"]; ok {
			fmt.Println("\\n--- done ---")
		}
	}
}`
    }
    return `package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"time"
)

func main() {
	apiURL := "${url}"
	apiKey := "${key}"

	payload, _ := json.Marshal(map[string]any{
		"message": "${message}",
		"stream":  false,
	})
	req, _ := http.NewRequest("POST", apiURL, bytes.NewReader(payload))
	req.Header.Set("Authorization", "Bearer "+apiKey)
	req.Header.Set("Content-Type", "application/json")

	client := &http.Client{Timeout: 300 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		panic(err)
	}
	defer resp.Body.Close()

	body, _ := io.ReadAll(resp.Body)
	var data map[string]any
	json.Unmarshal(body, &data)
	fmt.Println(data["content"])
	fmt.Println("session_id:", data["session_id"])
}`
  }
  if (streamMode.value) {
    return `curl -N "${url}" \\
  -H "Authorization: Bearer ${key}" \\
  -H "Content-Type: application/json" \\
  -d '{"message":"${message}","stream":true}'`
  }
  return `curl "${url}" \\
  -H "Authorization: Bearer ${key}" \\
  -H "Content-Type: application/json" \\
  -d '{"message":"${message}","stream":false}'`
})

const embedSnippet = computed(() => {
  const token = agent.value?.widget_token || 'YOUR_WIDGET_TOKEN'
  const id = agent.value?.agent_id || 'agent_xxx'
  return `<script
  src="${baseUrl}/agent-widget.js"
  data-agent-id="${id}"
  data-token="${token}"
  data-position="${appearance.position}"
  data-theme-color="${appearance.theme_color}"
  data-auto-open="${embedAutoOpen.value ? 'true' : 'false'}">
</${'script'}>`
})

const userSnippet = computed(() => {
  const token = agent.value?.widget_token || 'YOUR_WIDGET_TOKEN'
  const id = agent.value?.agent_id || 'agent_xxx'
  return `<script
  src="${baseUrl}/agent-widget.js"
  data-agent-id="${id}"
  data-token="${token}"
  data-position="${appearance.position}"
  data-theme-color="${appearance.theme_color}"
  data-user-id="USER_123"
  data-user-name="张三">
</${'script'}>

<!-- 也可以手动唤起助手 -->
<script>
  window.WeftrixWidget && window.WeftrixWidget.open();
</${'script'}>`
})

function mask(value: string) {
  if (!value) return '—'
  return `${value.slice(0, 8)}••••••••${value.slice(-4)}`
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    const area = document.createElement('textarea')
    area.value = text
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    document.execCommand('copy')
    document.body.removeChild(area)
  }
  ElMessage.success('已复制')
}

function modeLabel(mode: string) {
  return (
    {
      aiops: '运维模式',
      coding: '编程模式',
      creator: '创造模式',
      plugin: '插件模式',
      standard: '标准模式'
    }[mode] || mode
  )
}

function formatTime(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

function barHeight(value: number) {
  const max = Math.max(...(stats.value?.series || []).map((item) => item.total), 1)
  return Math.max(value > 0 ? 8 : 0, Math.round((value / max) * 100))
}

function formatTokens(value: number) {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
  if (value >= 1000) return `${(value / 1000).toFixed(1)}k`
  return String(value)
}

function formatExact(value: number) {
  return Number(value || 0).toLocaleString('zh-CN')
}

function fmtShort(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return `${date.getMonth() + 1}-${String(date.getDate()).padStart(2, '0')}`
}

function fmtClock(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

const chartAxisMax = computed(() => {
  const key = chartMetric.value === 'tokens' ? 'tokens' : 'avg_latency_ms'
  return Math.max(...(stats.value?.series || []).map((item) => Number(item[key]) || 0), 0)
})

const chartDots = computed(() => {
  const series = stats.value?.series || []
  const key = chartMetric.value === 'tokens' ? 'tokens' : 'avg_latency_ms'
  const max = Math.max(...series.map((item) => Number(item[key]) || 0), 1)
  return series.map((item, index) => ({
    x: ((index + 0.5) / Math.max(series.length, 1)) * 100,
    y: 92 - ((Number(item[key]) || 0) / max) * 84
  }))
})

const chartPoints = computed(() =>
  chartDots.value.map((point) => `${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(' ')
)

function versionLabel(id?: string | null) {
  return versions.value.find((item) => item.id === id)?.label || '—'
}

async function loadVersions() {
  try {
    const res = await listAgentVersions(agentId)
    versions.value = res.data
    if (!versionId.value && agent.value?.current_version_id) {
      versionId.value = agent.value.current_version_id
    }
  } catch {
    versions.value = []
  }
}

async function saveVersion() {
  if (!agent.value) return
  versionBusy.value = true
  try {
    const res = await createAgentVersion(agent.value.agent_id)
    versions.value.unshift(res.data)
    versionId.value = res.data.id
    ElMessage.success(`已保存版本 ${res.data.label}`)
    await loadAgent()
  } catch {
    ElMessage.error('保存版本失败，请重试')
  } finally {
    versionBusy.value = false
  }
}

async function rollbackToVersion() {
  if (!agent.value || !versionId.value) return
  try {
    await ElMessageBox.confirm(
      `将线上配置回滚到 ${versionLabel(versionId.value)}？灰度配置会同时关闭。`,
      '回滚版本',
      { type: 'warning' }
    )
  } catch {
    return
  }
  try {
    const res = await rollbackAgentVersion(agent.value.agent_id, versionId.value)
    agent.value = res.data
    await Promise.all([loadStats(), loadVersions()])
    ElMessage.success('已回滚到所选版本')
  } catch {
    ElMessage.error('回滚失败，请重试')
  }
}

async function applyCanary() {
  if (!agent.value) return
  try {
    const res = await setAgentCanary(
      agent.value.agent_id,
      canaryVersionId.value || null,
      canaryPercent.value
    )
    agent.value = res.data
    ElMessage.success(
      res.data.canary_version_id
        ? `灰度已生效：${versionLabel(res.data.canary_version_id)} · ${res.data.canary_percent}%`
        : '已关闭灰度发布'
    )
  } catch {
    ElMessage.error('灰度配置失败，请重试')
  }
}

async function saveAccessMode() {
  if (!agent.value) return
  savingAccess.value = true
  try {
    const res = await updateAgent(agent.value.agent_id, {
      access_mode: accessMode.value
    })
    agent.value = res.data
    ElMessage.success('运行权限已保存')
  } catch {
    ElMessage.error('运行权限保存失败，请重试')
  } finally {
    savingAccess.value = false
  }
}

async function saveRateLimit() {
  if (!agent.value) return
  savingRate.value = true
  try {
    const res = await updateAgent(agent.value.agent_id, {
      rate_limit_per_minute: rateLimit.value
    })
    agent.value = res.data
    ElMessage.success(rateLimit.value ? `已启用限流：${rateLimit.value} 次/分钟/IP` : '已关闭限流')
  } catch {
    ElMessage.error('限流配置保存失败，请重试')
  } finally {
    savingRate.value = false
  }
}

function fillCurrentOrigin() {
  const current = window.location.origin
  const list = originList.value
  if (!list.includes(current)) {
    originsText.value = [...list, current].join('\n')
  }
}

async function openCalls(date: string) {
  callsDate.value = date
  callsOpen.value = true
  callsLoading.value = true
  try {
    const res = await listAgentCalls(agentId, date)
    callRows.value = res.data
  } catch {
    callRows.value = []
    ElMessage.error('读取调用明细失败')
  } finally {
    callsLoading.value = false
  }
}

async function loadAgent() {
  try {
    const res = await getAgent(agentId)
    agent.value = res.data
    Object.assign(appearance, res.data.appearance || {})
    originsText.value = (res.data.allowed_origins || []).join('\n')
    enabled.value = res.data.enabled
    rateLimit.value = res.data.rate_limit_per_minute || 0
    accessMode.value = res.data.access_mode || 'workspace'
    canaryVersionId.value = res.data.canary_version_id || ''
    canaryPercent.value = res.data.canary_percent || 10
  } catch {
    ElMessage.error('智能体不存在或已下线')
    router.push('/agents')
  }
}

async function loadStats() {
  try {
    const res = await getAgentStats(agentId)
    stats.value = res.data
  } catch {
    stats.value = null
  }
}

async function saveAppearance() {
  if (!agent.value) return
  savingAppearance.value = true
  try {
    const res = await updateAgent(agent.value.agent_id, { appearance: { ...appearance } })
    agent.value = res.data
    Object.assign(appearance, res.data.appearance)
    ElMessage.success('外观配置已保存')
  } catch {
    ElMessage.error('外观配置保存失败，请重试')
  } finally {
    savingAppearance.value = false
  }
}

async function saveOrigins() {
  if (!agent.value) return
  savingOrigins.value = true
  try {
    const res = await updateAgent(agent.value.agent_id, {
      allowed_origins: originList.value
    })
    agent.value = res.data
    originsText.value = (res.data.allowed_origins || []).join('\n')
    ElMessage.success('域名白名单已保存')
  } catch {
    ElMessage.error('域名白名单保存失败，请重试')
  } finally {
    savingOrigins.value = false
  }
}

async function toggleEnabled(value: boolean) {
  if (!agent.value) return
  try {
    const res = await updateAgent(agent.value.agent_id, { enabled: value })
    agent.value = res.data
    ElMessage.success(value ? '已启用对外调用' : '已停用对外调用')
  } catch {
    enabled.value = !value
  }
}

async function rotate(kind: 'api' | 'widget') {
  if (!agent.value) return
  try {
    await ElMessageBox.confirm(
      `重新生成后旧 ${kind === 'api' ? 'API Key' : 'Widget Token'} 将立即失效，确定继续？`,
      '重新生成凭证',
      { type: 'warning' }
    )
  } catch {
    return
  }
  try {
    const res = await rotateAgentKey(agent.value.agent_id, kind)
    if (kind === 'api') {
      agent.value.api_key = res.data.value
      keyVisible.value = true
    } else {
      agent.value.widget_token = res.data.value
      widgetVisible.value = true
      reloadPreview()
    }
    ElMessage.success('凭证已更新，请同步更新调用方')
  } catch {
    ElMessage.error('凭证更新失败，请重试')
  }
}

async function revoke() {
  if (!agent.value) return
  try {
    await ElMessageBox.confirm(
      '吊销后外部调用与网页嵌入立即失效，底层 Agent 预设仍保留。确定吊销？',
      '吊销发布',
      { type: 'warning' }
    )
  } catch {
    return
  }
  try {
    await deleteAgent(agent.value.agent_id)
    ElMessage.success('已吊销发布')
    router.push('/agents')
  } catch {
    ElMessage.error('吊销失败，请重试')
  }
}

function reloadPreview() {
  previewKey.value += 1
}

function syncPreview() {
  const payload = {
    type: 'weftrix-preview-config',
    config: {
      ...appearance,
      name: agent.value?.name || '',
      theme: previewTheme.value
    }
  }
  document
    .querySelectorAll<HTMLIFrameElement>('.widget-preview iframe')
    .forEach((frame) => frame.contentWindow?.postMessage(payload, '*'))
}

watch(
  appearance,
  () => {
    nextTick(syncPreview)
  },
  { deep: true }
)

watch(tab, (value) => {
  if (value === 'stats') void loadStats()
  if (value === 'embed' || value === 'appearance') {
    nextTick(syncPreview)
  }
})

watch(
  () => appearance.position,
  () => {
    reloadPreview()
  }
)

onMounted(async () => {
  loading.value = true
  try {
    await loadAgent()
    await Promise.all([loadStats(), loadVersions()])
  } finally {
    loading.value = false
  }
})
</script>

<style scoped lang="scss">
.publish-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  width: 100%;
  max-width: none;
  margin: 0;
}

.publish-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 20px 24px;
  background:
    radial-gradient(600px 160px at 0% 0%, rgb(59 130 246 / 10%), transparent 70%),
    var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 16px;
  box-shadow: var(--app-shadow-sm);
}

.ph-main {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.ph-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 56px;
  height: 56px;
  font-size: 28px;
  background: linear-gradient(135deg, rgb(59 130 246 / 16%), rgb(109 94 252 / 16%));
  border: 1px solid rgb(59 130 246 / 18%);
  border-radius: 16px;
}

.ph-text {
  min-width: 0;

  h2 {
    margin: 0;
    font-size: 20px;
    font-weight: 800;
    color: var(--app-text-1);
  }

  p {
    margin: 6px 0 0;
    font-size: 12.5px;
    color: var(--app-text-3);
  }
}

.ph-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.ph-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin-top: 8px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.ph-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 14px;
}

.publish-body {
  padding: 8px 20px 20px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 16px;
  box-shadow: var(--app-shadow-sm);
}

.publish-tabs {
  :deep(.el-tabs__header) {
    margin-bottom: 18px;
  }

  :deep(.el-tabs__item) {
    height: 46px;
    font-size: 13px;
  }
}

.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

/* ------------------------------------------------ 凭证 */
.cred-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.cred-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px 16px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 11px;
}

.cred-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--app-text-3);
  letter-spacing: 0.3px;
}

.cred-value {
  overflow: hidden;
  font-size: 12.5px;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mono {
  font-family: 'JetBrains Mono', Consolas, Menlo, monospace;
}

.cred-actions {
  display: flex;
  gap: 12px;
}

.copy-link {
  align-self: flex-start;
  padding: 0;
  font-size: 11.5px;
  color: #2563eb;
  cursor: pointer;
  background: none;
  border: none;

  &:hover {
    text-decoration: underline;
  }

  &.danger {
    color: #dc2626;
  }
}

.api-alert {
  margin: 14px 0;
}

.code-section {
  margin-top: 6px;
}

.code-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  margin-bottom: 10px;
}

.seg {
  display: inline-flex;
  max-width: 100%;
  padding: 3px;
  overflow-x: auto;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 9px;
  scrollbar-width: none;

  &::-webkit-scrollbar {
    display: none;
  }
}

.seg-btn {
  flex: 0 0 auto;
  padding: 5px 11px;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 7px;
  transition: all 0.16s;

  &.active {
    font-weight: 600;
    color: #2563eb;
    background: var(--app-surface);
    box-shadow: 0 1px 4px rgb(15 23 42 / 10%);
  }
}

.code-options {
  display: flex;
  align-items: center;
  gap: 8px;
}

.opt-label {
  font-size: 12px;
  color: var(--app-text-3);
}

/* ------------------------------------------------ 嵌入 */
.embed-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 420px;
  gap: 20px;
}

.section-title {
  margin-bottom: 10px;

  h3 {
    margin: 0;
    font-size: 13.5px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  p {
    margin: 4px 0 0;
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  &--mt {
    margin-top: 22px;
  }
}

.embed-token {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  margin-top: 12px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.token-text {
  max-width: 340px;
  margin-top: 4px;
  overflow: hidden;
  font-size: 12px;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.origin-box {
  padding: 12px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.origin-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.danger-zone {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px;
  margin-top: 20px;
  background: rgb(239 68 68 / 4%);
  border: 1px solid rgb(239 68 68 / 18%);
  border-radius: 10px;

  strong {
    display: block;
    font-size: 12.5px;
    color: #b91c1c;
  }

  small {
    display: block;
    margin-top: 2px;
    font-size: 11px;
    color: var(--app-text-3);
  }
}

/* ------------------------------------------------ 预览 */
.preview-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-2);
}

.widget-preview {
  overflow: hidden;
  background: var(--app-bg);
  border: 1px solid var(--app-border);
  border-radius: 12px;
  box-shadow: var(--app-shadow-sm);
}

.browser-bar {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 8px 10px;
  background: var(--app-surface);
  border-bottom: 1px solid var(--app-border);

  i {
    width: 8px;
    height: 8px;
    background: #e5e7eb;
    border-radius: 50%;

    &:nth-child(1) { background: #f87171; }
    &:nth-child(2) { background: #fbbf24; }
    &:nth-child(3) { background: #34d399; }
  }

  span {
    flex: 1;
    padding: 2px 8px;
    margin-left: 6px;
    overflow: hidden;
    font-size: 10px;
    color: var(--app-text-3);
    text-overflow: ellipsis;
    white-space: nowrap;
    background: var(--app-surface-soft);
    border-radius: 5px;
  }
}

.browser-body {
  position: relative;
  height: 560px;
  padding: 18px;
  background:
    linear-gradient(180deg, rgb(248 250 252 / 90%), rgb(241 245 249 / 90%));
}

.mock-lines {
  display: flex;
  flex-direction: column;
  gap: 10px;

  span {
    display: block;
    height: 10px;
    background: rgb(148 163 184 / 22%);
    border-radius: 4px;

    &:nth-child(1) { width: 42%; }
    &:nth-child(2) { width: 80%; }
    &:nth-child(3) { width: 66%; }
    &:nth-child(4) { width: 74%; }
  }
}

.preview-frame {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  border: 0;
}

.preview-tip {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--app-text-3);
}

/* ------------------------------------------------ 外观 */
.appearance-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 440px;
  gap: 24px;
}

.appearance-form {
  :deep(.el-form-item__label) {
    padding-bottom: 5px;
    font-size: 12px;
    font-weight: 600;
    color: var(--app-text-2);
  }
}

.color-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
}

.swatches {
  display: flex;
  gap: 6px;
}

.swatch {
  width: 22px;
  height: 22px;
  cursor: pointer;
  border: 2px solid transparent;
  border-radius: 6px;
  transition: transform 0.14s;

  &:hover {
    transform: scale(1.1);
  }

  &.active {
    border-color: var(--app-text-1);
  }
}

.color-input {
  width: 110px;
}

.icon-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.icon-chip {
  width: 32px;
  height: 32px;
  font-size: 16px;
  cursor: pointer;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 8px;

  &.active {
    background: rgb(59 130 246 / 10%);
    border-color: rgb(59 130 246 / 45%);
  }
}

.icon-input {
  width: 60px;
}

.form-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-top: 14px;
  border-top: 1px solid var(--app-border);
}

.form-tip {
  font-size: 11.5px;
  color: var(--app-text-3);
}

/* ------------------------------------------------ 统计 */
.stat-cards {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.stat-card {
  padding: 16px 18px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 12px;

  span {
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  strong {
    display: block;
    margin: 6px 0 2px;
    font-size: 24px;
    font-weight: 800;
    color: var(--app-text-1);
  }

  small {
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.chart-card,
.endpoint-card {
  padding: 18px;
  margin-top: 14px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 12px;

  h3 {
    margin: 0;
    font-size: 13px;
    font-weight: 700;
    color: var(--app-text-1);
  }
}

.chart-head {
  display: flex;
  align-items: center;
  justify-content: space-between;

  span {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.bars {
  display: flex;
  align-items: flex-end;
  justify-content: space-around;
  height: 190px;
  padding: 14px 6px 0;
  margin-top: 8px;
  border-bottom: 1px solid var(--app-border);
}

.bar-col {
  position: relative;
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  height: 100%;
  outline: none;
}

.bar-stack {
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  width: 26px;
  height: 100%;
  overflow: hidden;
  border-radius: 6px 6px 0 0;
}

.bar {
  width: 100%;
  transition: height 0.4s ease;

  &.success {
    background: linear-gradient(180deg, #60a5fa, #2563eb);
  }

  &.failed {
    background: #fca5a5;
  }
}

.bar-value {
  font-size: 10.5px;
  color: var(--app-text-2);
}

.bar-date {
  font-size: 10px;
  color: var(--app-text-3);
}

.chart-legend {
  display: flex;
  gap: 16px;
  justify-content: center;
  margin-top: 10px;
  font-size: 11px;
  color: var(--app-text-3);

  span {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
}

.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;

  &.success { background: #2563eb; }
  &.failed { background: #fca5a5; }
}

.endpoint-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--app-border);

  code {
    font-family: 'JetBrains Mono', Consolas, monospace;
    font-size: 12px;
    color: var(--app-text-2);
    word-break: break-all;
  }
}

.endpoint-tip {
  margin: 10px 0 0;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--app-text-3);

  code {
    padding: 1px 5px;
    background: var(--app-surface);
    border: 1px solid var(--app-border);
    border-radius: 4px;
  }
}

/* ------------------------------------------------ 版本 / 灰度 / 限流 */
.version-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  background:
    radial-gradient(520px 120px at 0% 0%, rgb(59 130 246 / 6%), transparent 70%),
    var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 12px;
}

.vs-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;

  .el-icon {
    color: #2563eb;
  }

  strong {
    font-size: 13px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.vs-right {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: 6px;
  padding: 4px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 12px;

  :deep(.vs-select) {
    flex: 0 1 140px;
    width: 140px;
    min-width: 108px;

    .el-select__wrapper {
      min-height: 30px;
      padding: 0 10px;
      font-size: 12px;
      background: var(--app-surface);
      border-radius: 8px;
      box-shadow: none;
      transition: box-shadow 0.18s ease;
    }

    .el-select__wrapper:hover,
    .el-select__wrapper.is-focused {
      box-shadow: 0 0 0 3px rgb(59 130 246 / 10%);
    }
  }

  :deep(.vs-btn) {
    flex: 0 0 auto;
    height: 30px;
    padding: 0 10px;
    margin-left: 0 !important;
    font-size: 12px;
    font-weight: 500;
    color: var(--app-text-2);
    background: var(--app-surface);
    border-color: transparent;
    border-radius: 8px;
    box-shadow: none;
    transition: color 0.18s ease, background 0.18s ease, box-shadow 0.18s ease;

    .el-icon {
      margin-right: 4px;
      font-size: 13px;
    }

    &:hover:not(.is-disabled) {
      color: #2563eb;
      background: rgb(59 130 246 / 8%);
      border-color: rgb(59 130 246 / 22%);
    }
  }

  :deep(.vs-btn.is-disabled) {
    color: var(--app-text-3);
    background: transparent;
    border-color: transparent;
  }

  :deep(.vs-btn--canary) {
    color: #fff;
    background: linear-gradient(135deg, #3b82f6, #6d5efc);
    border-color: transparent;
    box-shadow: 0 6px 14px rgb(59 130 246 / 24%);

    &:hover:not(.is-disabled) {
      color: #fff;
      background: linear-gradient(135deg, #2f74ea, #5f4ff0);
      box-shadow: 0 8px 18px rgb(59 130 246 / 32%);
      transform: translateY(-1px);
    }
  }
}

@media (max-width: 720px) {
  .version-strip {
    align-items: stretch;
  }

  .vs-right {
    flex-wrap: wrap;
    width: 100%;

    :deep(.vs-select) {
      flex: 1 1 100%;
      width: 100%;
    }

    :deep(.vs-btn) {
      flex: 1 1 0;
      padding: 0 8px;
    }
  }
}

.canary-panel {
  .canary-tip {
    margin: 0 0 8px;
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.canary-slider {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 10px 0 4px;
  font-size: 12px;
  color: var(--app-text-2);

  .el-slider {
    flex: 1;
  }

  b {
    min-width: 36px;
    color: #2563eb;
    text-align: right;
  }
}

.canary-apply {
  width: 100%;
  margin-top: 6px;
}

.canary-active {
  margin: 8px 0 0;
  font-size: 11px;
  color: #059669;
}

.rate-card {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  margin-top: 12px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 12px;
}

.rate-info {
  strong {
    display: block;
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    display: block;
    margin-top: 3px;
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.rate-control {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 11.5px;
  color: var(--app-text-3);

  em {
    font-style: normal;
    color: #b45309;
  }
}

/* ------------------------------------------------ 嵌入参数 / 设备预览 */
.embed-options {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  padding: 12px 14px;
  margin-top: 10px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.opt-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--app-text-2);
}

.embed-advanced {
  margin-top: 10px;

  :deep(.el-collapse-item__header) {
    font-size: 12px;
  }
}

.advanced-title {
  font-size: 12px;
  color: var(--app-text-2);
}

.advanced-tip {
  margin: 0 0 8px;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--app-text-3);
}

.origin-tip {
  margin: 6px 0 0;
  font-size: 11px;
  color: var(--app-text-3);
}

.origin-foot .copy-link {
  margin-left: 6px;
}

.preview-head {
  gap: 10px;
}

.preview-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.widget-preview.device-tablet {
  max-width: 560px;
  margin: 0 auto;
}

.widget-preview.device-mobile {
  max-width: 360px;
  margin: 0 auto;
}

.widget-preview.theme-dark .browser-body {
  background: linear-gradient(180deg, #0f172a, #1e293b);
}

.widget-preview.theme-dark .browser-bar {
  background: #111827;
  border-bottom-color: #1f2937;

  span {
    color: #94a3b8;
    background: #1f2937;
  }
}

/* ------------------------------------------------ 统计增强 */
.stat-cards {
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
}

.stat-card strong em {
  margin-left: 3px;
  font-size: 12px;
  font-style: normal;
  font-weight: 600;
  color: var(--app-text-3);
}

.insight-grid {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 12px;
  margin-top: 12px;
}

.insight-card {
  padding: 14px 16px;
  background: linear-gradient(135deg, rgb(59 130 246 / 7%), transparent), var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 12px;

  > span {
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  strong {
    display: block;
    margin: 5px 0 2px;
    font-size: 22px;
    font-weight: 800;
    color: #2563eb;
  }

  small {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.top-questions {
  padding-left: 18px;
  margin: 8px 0 0;

  li {
    margin-bottom: 4px;
    overflow: hidden;
    font-size: 12px;
    color: var(--app-text-2);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.chart-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;

  span {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.dual-chart {
  position: relative;
  padding-right: 46px;
}

.axis-right {
  position: absolute;
  top: 2px;
  right: 0;
  font-size: 11px;
  font-weight: 600;
  color: #7c3aed;

  i {
    display: block;
    font-size: 9.5px;
    font-style: normal;
    font-weight: 400;
    color: var(--app-text-3);
  }
}

.trend-line {
  position: absolute;
  inset: 14px 6px 0;
  width: calc(100% - 12px);
  height: calc(100% - 14px);
  pointer-events: none;
}

.dual-chart .bars {
  position: relative;
  margin-right: 0;
}

.bar-col.clickable {
  cursor: pointer;
  border-radius: 8px;
  transition: background-color 0.16s;

  &:hover,
  &.active {
    background: rgb(59 130 246 / 7%);
  }
}

/* 趋势图悬浮数据卡 */
.trend-tip {
  position: absolute;
  top: 2px;
  left: 50%;
  z-index: 6;
  width: 184px;
  padding: 10px 12px;
  pointer-events: none;
  background: rgb(15 23 42 / 94%);
  border: 1px solid rgb(255 255 255 / 8%);
  border-radius: 10px;
  box-shadow: 0 16px 34px rgb(15 23 42 / 26%);
  transform: translateX(-50%);

  &::after {
    position: absolute;
    bottom: -5px;
    left: 50%;
    width: 9px;
    height: 9px;
    background: rgb(15 23 42 / 94%);
    content: '';
    transform: translateX(-50%) rotate(45deg);
  }

  .tip-left & {
    left: 0;
    transform: none;

    &::after {
      left: 22px;
    }
  }

  .tip-right & {
    right: 0;
    left: auto;
    transform: none;

    &::after {
      right: 22px;
      left: auto;
    }
  }
}

.tip-date {
  padding-bottom: 6px;
  margin-bottom: 5px;
  font-size: 11px;
  font-weight: 600;
  color: #e2e8f0;
  border-bottom: 1px solid rgb(255 255 255 / 10%);
}

.tip-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.4;

  > span {
    color: rgb(255 255 255 / 58%);
  }

  strong {
    font-weight: 600;
    color: #f8fafc;

    .ok {
      font-style: normal;
      color: #34d399;
    }

    .bad {
      font-style: normal;
      color: #f87171;
    }
  }
}

.tip-action {
  padding-top: 6px;
  margin-top: 7px;
  font-size: 9.5px;
  color: #93c5fd;
  text-align: center;
  border-top: 1px solid rgb(255 255 255 / 10%);
}

.tip-enter-active,
.tip-leave-active {
  transition:
    opacity 0.16s ease,
    transform 0.16s ease;
}

.tip-enter-from,
.tip-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(4px);
}

.tip-left .tip-enter-from,
.tip-left .tip-leave-to,
.tip-right .tip-enter-from,
.tip-right .tip-leave-to {
  transform: translateY(4px);
}

.dot.line {
  background: #7c3aed;
  border-radius: 50%;
}

.legend-hint {
  margin-left: auto;
  color: #2563eb;
}

.calls-body {
  min-height: 200px;
}

.call-ok {
  color: #059669;
}

.call-bad {
  color: #dc2626;
}

@media (max-width: 1080px) {
  .embed-grid,
  .appearance-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .cred-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .insight-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
