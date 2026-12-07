<template>
  <div class="login-page">
    <!-- 背景层：深空网格 / 光晕 / 轨道 / 扫描线 -->
    <div class="bg-grid" aria-hidden="true" />
    <div class="glow glow--a" aria-hidden="true" />
    <div class="glow glow--b" aria-hidden="true" />
    <div class="scanline" aria-hidden="true" />
    <div class="orbits" aria-hidden="true">
      <span class="orbit orbit--1" />
      <span class="orbit orbit--2" />
      <span class="orbit orbit--3" />
    </div>

    <!-- 左上角品牌标识 -->
    <header class="site-head">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true">
          <img src="/logo.png?v=3" alt="" />
        </span>
        <div class="brand-text">
          <span class="brand-word">Weftrix</span>
          <span class="brand-sub">Intelligent Agent Platform</span>
        </div>
      </div>
      <div class="head-meta">
        <span class="status-dot" />
        <span>System Online</span>
        <span class="head-divider" />
        <span>v0.1.1</span>
      </div>
    </header>

    <main class="login-main">
      <!-- 左：品牌叙述 -->
      <section class="intro">
        <p class="kicker"><span class="kicker-rule" />Weftrix Console</p>
        <h1>让智能成为<br /><span class="title-accent">基础设施</span></h1>
        <p class="lead">
          Weftrix 将模型、工具与知识编排为可运行、可观测、可治理的智能体系统，
          让复杂任务在受控环境中自动完成。
        </p>

        <ul class="facts">
          <li>
            <span class="fact-num">01</span>
            <div class="fact-body">
              <b>可控运行</b>
              <p>私有化部署，模型与数据不出边界。</p>
            </div>
          </li>
          <li>
            <span class="fact-num">02</span>
            <div class="fact-body">
              <b>过程可查</b>
              <p>完整轨迹与审计，可逐步复盘。</p>
            </div>
          </li>
          <li>
            <span class="fact-num">03</span>
            <div class="fact-body">
              <b>结果可用</b>
              <p>文档表格直接落到工作区。</p>
            </div>
          </li>
          <li>
            <span class="fact-num">04</span>
            <div class="fact-body">
              <b>协作扩展</b>
              <p>多智能体、MCP 与定时任务。</p>
            </div>
          </li>
        </ul>

        <div class="intro-meta">
          <span>PRIVATE DEPLOYMENT</span>
          <span class="meta-dot" />
          <span>AUDIT READY</span>
          <span class="meta-dot" />
          <span>MULTI-MODEL</span>
        </div>
      </section>

      <!-- 中：运行时编排示意（宽屏填充留白） -->
      <figure class="viz" aria-hidden="true">
        <figcaption class="viz-head">
          <span class="viz-pulse" />
          Runtime Topology
        </figcaption>

        <svg class="viz-map" viewBox="0 0 300 340" role="presentation">
          <defs>
            <linearGradient id="vizLine" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#5fe3d0" stop-opacity="0.55" />
              <stop offset="100%" stop-color="#6bb8ff" stop-opacity="0.12" />
            </linearGradient>
            <linearGradient id="vizCore" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stop-color="#0e2c33" stop-opacity="0.94" />
              <stop offset="100%" stop-color="#0b1a2b" stop-opacity="0.94" />
            </linearGradient>
          </defs>

          <!-- 连线 -->
          <g stroke="url(#vizLine)" stroke-width="1.2" stroke-dasharray="3 5">
            <path d="M94 82 C94 118 104 138 120 148" />
            <path d="M206 82 C206 118 196 138 180 148" />
            <path d="M94 258 C94 222 104 202 120 204" />
            <path d="M206 258 C206 222 196 202 180 204" />
          </g>

          <!-- 数据脉冲 -->
          <g fill="#5fe3d0">
            <circle class="viz-dot" r="2.6">
              <animateMotion
                dur="3.6s"
                begin="0s"
                repeatCount="indefinite"
                path="M94 82 C94 118 104 138 120 148"
              />
            </circle>
            <circle class="viz-dot" r="2.6" fill="#6bb8ff">
              <animateMotion
                dur="3.6s"
                begin="-1.2s"
                repeatCount="indefinite"
                path="M206 82 C206 118 196 138 180 148"
              />
            </circle>
            <circle class="viz-dot" r="2.2">
              <animateMotion
                dur="4.2s"
                begin="-2.1s"
                repeatCount="indefinite"
                path="M94 258 C94 222 104 202 120 204"
              />
            </circle>
            <circle class="viz-dot" r="2.2" fill="#d8f6ff">
              <animateMotion
                dur="4.2s"
                begin="-0.6s"
                repeatCount="indefinite"
                path="M206 258 C206 222 196 202 180 204"
              />
            </circle>
          </g>

          <!-- 四个能力节点 -->
          <g>
            <rect x="16" y="44" width="78" height="38" rx="10" />
            <rect x="206" y="44" width="78" height="38" rx="10" />
            <rect x="16" y="258" width="78" height="38" rx="10" />
            <rect x="206" y="258" width="78" height="38" rx="10" />
          </g>
          <g class="viz-node-label" text-anchor="middle">
            <text x="55" y="62">模型</text>
            <text class="viz-node-sub" x="55" y="74">LLM</text>
            <text x="245" y="62">工具</text>
            <text class="viz-node-sub" x="245" y="74">MCP</text>
            <text x="55" y="276">知识</text>
            <text class="viz-node-sub" x="55" y="288">RAG</text>
            <text x="245" y="276">工作区</text>
            <text class="viz-node-sub" x="245" y="288">FS</text>
          </g>

          <!-- 中心运行时 -->
          <rect
            class="viz-core"
            x="82"
            y="145"
            width="136"
            height="62"
            rx="14"
            fill="url(#vizCore)"
          />
          <g text-anchor="middle">
            <text class="viz-core-title" x="150" y="168">WEFTRIX</text>
            <text class="viz-core-sub" x="150" y="186">AGENT RUNTIME</text>
          </g>
        </svg>

        <p class="viz-cap">
          模型、工具、知识与工作区<br />
          在同一运行时内编排与协同
        </p>
      </figure>

      <!-- 右：登录面板 -->
      <section class="panel">
        <span class="corner corner--tl" aria-hidden="true" />
        <span class="corner corner--br" aria-hidden="true" />

        <header class="panel-head">
          <p class="panel-kicker">Secure Access</p>
          <h2>登录控制台</h2>
          <p class="panel-sub">使用平台账号继续</p>
        </header>

        <!-- 登录方式切换 -->
        <div v-if="smsEnabled" class="login-tabs">
          <button
            type="button"
            class="login-tab"
            :class="{ active: loginMode === 'password' }"
            @click="switchMode('password')"
          >
            <el-icon :size="14"><Lock /></el-icon>
            <span>账号密码</span>
          </button>
          <button
            type="button"
            class="login-tab"
            :class="{ active: loginMode === 'sms' }"
            @click="switchMode('sms')"
          >
            <el-icon :size="14"><Iphone /></el-icon>
            <span>手机验证码</span>
          </button>
        </div>

        <el-form :model="form" size="large" @submit.prevent="submit">
          <!-- 账号密码登录 -->
          <div v-if="loginMode === 'password'" class="form-panel">
            <el-form-item>
              <el-input
                v-model="form.username"
                class="login-input"
                placeholder="请输入用户名"
                :prefix-icon="User"
                autocomplete="username"
                @keyup.enter="onSubmit"
              />
            </el-form-item>
            <el-form-item>
              <el-input
                v-model="form.password"
                class="login-input"
                type="password"
                placeholder="请输入密码"
                :prefix-icon="Lock"
                show-password
                autocomplete="current-password"
                @keyup.enter="onSubmit"
              />
            </el-form-item>

            <div class="options-row">
              <div class="options-left">
                <el-checkbox v-model="remember" class="remember-check">记住密码</el-checkbox>
                <el-checkbox v-if="ldapEnabled" v-model="useLdap" class="remember-check">
                  LDAP 登录
                </el-checkbox>
              </div>
              <span class="forgot-hint">忘记密码请联系管理员</span>
            </div>

            <el-button
              class="login-btn"
              type="primary"
              :loading="loading"
              native-type="submit"
              @click="onSubmit"
            >
              <span>进入控制台</span>
              <el-icon class="btn-arrow"><ArrowRight /></el-icon>
            </el-button>
          </div>

          <!-- 手机验证码登录 -->
          <div v-else class="form-panel">
            <el-form-item>
              <el-input
                v-model="form.phone"
                class="login-input"
                placeholder="请输入已绑定的手机号"
                :prefix-icon="Iphone"
                maxlength="11"
                autocomplete="tel"
                @keyup.enter="onSmsSubmit"
              />
            </el-form-item>
            <el-form-item class="code-item">
              <el-input
                v-model="form.code"
                class="login-input code-input"
                placeholder="请输入 6 位验证码"
                :prefix-icon="Message"
                maxlength="6"
                autocomplete="one-time-code"
                @keyup.enter="onSmsSubmit"
              >
                <template #suffix>
                  <button
                    type="button"
                    class="send-code-btn"
                    :class="{ disabled: countdown > 0 || sending }"
                    :disabled="countdown > 0 || sending"
                    @click.stop="onSendCode"
                  >
                    {{ countdown > 0 ? `${countdown}s 后重发` : sending ? '发送中…' : '获取验证码' }}
                  </button>
                </template>
              </el-input>
            </el-form-item>

            <div v-if="debugCode" class="debug-hint" @click="fillDebugCode">
              <el-icon :size="12"><InfoFilled /></el-icon>
              <span>调试验证码 <b>{{ debugCode }}</b> · 点击填入</span>
            </div>

            <el-button
              class="login-btn sms-btn"
              type="primary"
              :loading="smsLoading"
              native-type="submit"
              @click="onSmsSubmit"
            >
              <span>进入控制台</span>
              <el-icon class="btn-arrow"><ArrowRight /></el-icon>
            </el-button>
          </div>

          <template v-if="loginMode === 'password'">
            <div v-if="oidcEnabled" class="divider">
              <span>或</span>
            </div>

            <el-button
              v-if="oidcEnabled"
              class="ldap-btn sso-btn"
              plain
              @click="startSso"
            >
              <el-icon :size="16"><Key /></el-icon>
              {{ oidcButtonText }}
            </el-button>

            <p v-if="useLdap || oidcEnabled" class="login-hint" :class="{ ldap: useLdap }">
              <el-icon :size="13"><InfoFilled /></el-icon>
              {{
                useLdap
                  ? '登录时将使用企业 LDAP 目录校验账号密码'
                  : '也可使用统一身份认证单点登录'
              }}
            </p>
          </template>

          <p v-else class="login-hint sms-hint">
            <el-icon :size="13"><InfoFilled /></el-icon>
            验证码发送至账号已绑定的手机号，5 分钟内有效
          </p>
        </el-form>

        <footer class="panel-foot">
          <el-icon :size="12"><Lock /></el-icon>
          <span>加密会话 · TLS 1.3</span>
        </footer>
      </section>
    </main>

    <footer class="page-foot">
      <span>© {{ year }} WEFTRIX</span>
      <span>PRIVATE CLOUD · v0.1.1</span>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted, onBeforeUnmount } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowRight,
  InfoFilled,
  Iphone,
  Key,
  Lock,
  Message,
  User
} from '@element-plus/icons-vue'
import { fetchLoginMethods, login, sendSmsCode, setToken, smsLogin } from '@/api/auth'

const router = useRouter()
const route = useRoute()
const loading = ref(false)
const remember = ref(false)
const useLdap = ref(false)
const ldapEnabled = ref(false)
const oidcEnabled = ref(false)
const oidcButtonText = ref('一键单点登录')
const year = new Date().getFullYear()
const form = reactive({ username: '', password: '', phone: '', code: '' })

/* ---- 手机验证码登录 ---- */
const loginMode = ref<'password' | 'sms'>('password')
const smsEnabled = ref(false)
const smsLoading = ref(false)
const sending = ref(false)
const countdown = ref(0)
const debugCode = ref('')
let countdownTimer: number | undefined

const PHONE_RE = /^1[3-9]\d{9}$/

const STORAGE = {
  remember: 'aiops_login_remember',
  username: 'aiops_login_username',
  password: 'aiops_login_password',
  ldap: 'aiops_login_ldap',
  phone: 'aiops_login_phone'
}

function encode(text: string): string {
  return btoa(encodeURIComponent(text))
}

function decode(text: string): string {
  try {
    return decodeURIComponent(atob(text))
  } catch {
    return ''
  }
}

onMounted(async () => {
  // OIDC 回调带回的平台令牌：写入本地登录态后直接进入系统
  const ssoToken = route.query.sso_token as string | undefined
  if (ssoToken) {
    setToken(ssoToken)
    ElMessage.success('单点登录成功')
    router.replace((route.query.redirect as string) || '/chat')
    return
  }
  const ssoError = route.query.sso_error as string | undefined
  if (ssoError) {
    ElMessage.error(ssoError)
  }

  form.username = localStorage.getItem(STORAGE.username) || ''
  form.password = decode(localStorage.getItem(STORAGE.password) || '')
  form.phone = localStorage.getItem(STORAGE.phone) || ''
  remember.value = localStorage.getItem(STORAGE.remember) === '1' && !!form.password
  useLdap.value = localStorage.getItem(STORAGE.ldap) === '1'

  // 外部认证入口由后端开关决定：OIDC 启用时才显示单点登录按钮
  try {
    const res = await fetchLoginMethods()
    oidcEnabled.value = res.data.oidc_enabled
    ldapEnabled.value = res.data.ldap_enabled
    oidcButtonText.value = res.data.oidc_button_text || '一键单点登录'
    smsEnabled.value = !!res.data.sms_enabled
    if (!ldapEnabled.value) useLdap.value = false
  } catch {
    ldapEnabled.value = false
    oidcEnabled.value = false
    smsEnabled.value = false
  }
})

onBeforeUnmount(() => {
  if (countdownTimer) window.clearInterval(countdownTimer)
})

function switchMode(mode: 'password' | 'sms') {
  if (loginMode.value === mode) return
  loginMode.value = mode
}

/** 表单提交统一入口：按当前选项卡分发 */
function submit() {
  if (loginMode.value === 'sms') onSmsSubmit()
  else onSubmit()
}

function startCountdown(seconds: number) {
  countdown.value = Math.max(1, Math.floor(seconds) || 60)
  if (countdownTimer) window.clearInterval(countdownTimer)
  countdownTimer = window.setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0) {
      countdown.value = 0
      if (countdownTimer) window.clearInterval(countdownTimer)
      countdownTimer = undefined
    }
  }, 1000)
}

/** 获取短信验证码 */
async function onSendCode() {
  if (sending.value || countdown.value > 0) return
  const phone = form.phone.trim()
  if (!PHONE_RE.test(phone)) {
    ElMessage.warning('请输入正确的 11 位手机号')
    return
  }
  sending.value = true
  try {
    const res = await sendSmsCode(phone)
    ElMessage.success('验证码已发送，请注意查收')
    debugCode.value = res.data.debug_code || ''
    localStorage.setItem(STORAGE.phone, phone)
    startCountdown(res.data.resend_in || 60)
  } catch {
    /* 错误提示由 axios 拦截器统一展示 */
  } finally {
    sending.value = false
  }
}

function fillDebugCode() {
  if (debugCode.value) form.code = debugCode.value
}

/** 手机验证码登录 */
async function onSmsSubmit() {
  const phone = form.phone.trim()
  if (!PHONE_RE.test(phone)) {
    ElMessage.warning('请输入正确的 11 位手机号')
    return
  }
  if (form.code.trim().length < 4) {
    ElMessage.warning('请输入收到的验证码')
    return
  }
  smsLoading.value = true
  try {
    const res = await smsLogin(phone, form.code.trim())
    setToken(res.data.token)
    localStorage.setItem(STORAGE.phone, phone)
    ElMessage.success(`欢迎，${res.data.display_name || res.data.username}`)
    router.push((route.query.redirect as string) || '/chat')
  } catch {
    /* 错误提示由 axios 拦截器统一展示 */
  } finally {
    smsLoading.value = false
  }
}

function startSso() {
  window.location.href = '/api/auth/oidc/login'
}

async function onSubmit() {
  const username = form.username.trim()
  if (!username || !form.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  loading.value = true
  try {
    const res = await login(username, form.password, useLdap.value)
    setToken(res.data.token)
    localStorage.setItem(STORAGE.username, username)
    localStorage.setItem(STORAGE.ldap, useLdap.value ? '1' : '0')
    if (remember.value) {
      localStorage.setItem(STORAGE.remember, '1')
      localStorage.setItem(STORAGE.password, encode(form.password))
    } else {
      localStorage.removeItem(STORAGE.remember)
      localStorage.removeItem(STORAGE.password)
    }
    ElMessage.success(`欢迎，${res.data.display_name || res.data.username}`)
    router.push((route.query.redirect as string) || '/chat')
  } catch {
    /* 错误提示由 axios 拦截器统一展示 */
  } finally {
    loading.value = false
  }
}
</script>

<style scoped lang="scss">
/* =========================================================
   基础：深空底色 + 青蓝冷光，不走紫粉渐变
   ========================================================= */
.login-page {
  --bg: #05080e;
  --panel: rgba(26, 42, 62, 0.78);
  --text: #f4fbff;
  --text-soft: #c6d8e4;
  --muted: #9bb1c1;
  --faint: #8198a8;
  --line: rgba(152, 206, 236, 0.26);
  --line-strong: rgba(152, 206, 236, 0.46);
  --accent: #5fe3d0;
  --accent-2: #6bb8ff;
  --mono: "JetBrains Mono", "SFMono-Regular", "Cascadia Mono", Consolas, monospace;

  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  width: 100%;
  min-height: 100vh;
  min-height: 100dvh;
  height: 100dvh;
  padding: clamp(76px, 11vh, 104px) 40px clamp(40px, 7vh, 72px);
  overflow-x: hidden;
  overflow-y: hidden;
  font-family: "Inter", "HarmonyOS Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif;
  color: var(--text);
  background:
    radial-gradient(72% 58% at 50% -8%, rgba(88, 178, 225, 0.38) 0%, transparent 62%),
    radial-gradient(52% 48% at 92% 88%, rgba(50, 178, 162, 0.24) 0%, transparent 66%),
    radial-gradient(42% 42% at 4% 34%, rgba(96, 168, 214, 0.12) 0%, transparent 72%),
    linear-gradient(180deg, #16263b 0%, #101e30 48%, #0b1725 100%);
}

/* 深空网格 */
.bg-grid {
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  background-image:
    linear-gradient(rgba(140, 198, 232, 0.09) 1px, transparent 1px),
    linear-gradient(90deg, rgba(140, 198, 232, 0.09) 1px, transparent 1px);
  background-size: 64px 64px;
  mask-image: radial-gradient(ellipse 82% 70% at 50% 44%, #000 0%, transparent 86%);
}

/* 冷光晕 */
.glow {
  position: fixed;
  z-index: 0;
  border-radius: 50%;
  pointer-events: none;
}

.glow--a {
  top: -240px;
  left: -180px;
  width: 640px;
  height: 640px;
  background: radial-gradient(circle, rgba(66, 158, 212, 0.34) 0%, transparent 66%);
}

.glow--b {
  right: -200px;
  bottom: -280px;
  width: 760px;
  height: 760px;
  background: radial-gradient(circle, rgba(46, 174, 160, 0.24) 0%, transparent 66%);
}

/* 扫描线 */
.scanline {
  position: fixed;
  top: 0;
  right: 0;
  left: 0;
  z-index: 2;
  height: 1px;
  pointer-events: none;
  background: linear-gradient(90deg, transparent, rgba(110, 231, 255, 0.32), transparent);
  animation: scan 11s linear infinite;
  opacity: 0.55;
}

@keyframes scan {
  0% {
    top: 4%;
    opacity: 0;
  }

  12% {
    opacity: 0.55;
  }

  88% {
    opacity: 0.55;
  }

  100% {
    top: 96%;
    opacity: 0;
  }
}

/* 轨道环 */
.orbits {
  position: fixed;
  top: 50%;
  right: -220px;
  z-index: 1;
  width: 740px;
  height: 740px;
  margin-top: -370px;
  pointer-events: none;
}

.orbit {
  position: absolute;
  border: 1px solid rgba(110, 200, 255, 0.12);
  border-radius: 50%;
}

.orbit--1 {
  inset: 0;
  animation: spin 64s linear infinite;
}

.orbit--2 {
  inset: 92px;
  border-color: rgba(95, 227, 208, 0.16);
  animation: spin 42s linear infinite reverse;
}

.orbit--3 {
  inset: 192px;
  border-color: rgba(110, 200, 255, 0.1);
  animation: spin 30s linear infinite;
}

.orbit::after {
  content: '';
  position: absolute;
  top: -3px;
  left: 50%;
  width: 5px;
  height: 5px;
  background: var(--accent);
  border-radius: 50%;
  box-shadow: 0 0 12px rgba(95, 227, 208, 0.9);
}

.orbit--2::after {
  background: var(--accent-2);
  box-shadow: 0 0 12px rgba(107, 184, 255, 0.9);
}

.orbit--3::after {
  width: 4px;
  height: 4px;
  background: #d8f6ff;
  box-shadow: 0 0 10px rgba(216, 246, 255, 0.8);
}

@keyframes spin {
  from {
    transform: rotate(0deg);
  }

  to {
    transform: rotate(360deg);
  }
}

/* =========================================================
   顶部：左侧 Logo + 系统状态
   ========================================================= */
.site-head {
  position: absolute;
  top: 0;
  right: 0;
  left: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 26px 40px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 14px;
}

.brand-mark {
  display: block;
  width: 42px;
  height: 42px;
  border-radius: 10px;
  box-shadow:
    0 0 26px rgba(95, 227, 208, 0.2),
    0 0 0 1px rgba(110, 231, 255, 0.08);

  svg,
  img {
    display: block;
    width: 100%;
    height: 100%;
  }

  img {
    border-radius: 9px;
  }
}

.brand-text {
  display: flex;
  flex-direction: column;
}

.brand-word {
  font-size: 18px;
  font-weight: 650;
  letter-spacing: 0.04em;
  color: var(--text);
}

.brand-sub {
  margin-top: 2px;
  font-family: var(--mono);
  font-size: 9.5px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--faint);
}

.head-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-family: var(--mono);
  font-size: 9.5px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
}

.status-dot {
  width: 6px;
  height: 6px;
  background: var(--accent);
  border-radius: 50%;
  box-shadow: 0 0 10px rgba(95, 227, 208, 0.9);
  animation: pulse 2.4s ease-in-out infinite;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 1;
    transform: scale(1);
  }

  50% {
    opacity: 0.45;
    transform: scale(0.82);
  }
}

.head-divider {
  width: 1px;
  height: 10px;
  background: var(--line-strong);
}

/* =========================================================
   主体：左叙述 + 右控制台面板
   ========================================================= */
.login-main {
  position: relative;
  z-index: 10;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px 408px;
  gap: clamp(36px, 3vw, 72px);
  align-items: center;
  width: 100%;
  max-width: 1560px;
  margin: 0 auto;
  animation: rise 0.65s cubic-bezier(0.22, 0.85, 0.3, 1) both;
}

@keyframes rise {
  from {
    opacity: 0;
    transform: translateY(16px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.intro {
  justify-self: center;
  max-width: 700px;
  min-width: 0;
}

.kicker {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0 0 26px;
  font-family: var(--mono);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.24em;
  text-transform: uppercase;
  color: var(--accent);
}

.kicker-rule {
  flex: none;
  width: 30px;
  height: 1px;
  background: linear-gradient(90deg, var(--accent), transparent);
}

.intro h1 {
  margin: 0 0 24px;
  font-family: "Bahnschrift", "DIN Alternate", "HarmonyOS Sans SC", "Microsoft YaHei", sans-serif;
  font-size: clamp(40px, 4.4vw, 58px);
  font-weight: 600;
  line-height: 1.26;
  letter-spacing: 0.02em;
  color: var(--text);
}

.title-accent {
  background: linear-gradient(100deg, #f2fbff 8%, #a9e8ff 58%, #7ff0dd 100%);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}

.lead {
  max-width: 540px;
  margin: 0 0 28px;
  font-size: 14px;
  line-height: 1.95;
  color: var(--text-soft);
}

.facts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  grid-auto-rows: 1fr;
  gap: 12px;
  max-width: 600px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.facts li {
  display: grid;
  grid-template-columns: 26px 1fr;
  align-items: start;
  gap: 12px;
  padding: 16px;
  background: linear-gradient(180deg, rgba(18, 36, 54, 0.42), rgba(9, 20, 33, 0.26));
  border: 1px solid var(--line);
  border-radius: 10px;
  transition: border-color 0.2s ease, background 0.2s ease;
}

.facts li:hover {
  background: linear-gradient(180deg, rgba(22, 44, 66, 0.55), rgba(11, 24, 38, 0.35));
  border-color: var(--line-strong);
}

.fact-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  font-family: var(--mono);
  font-size: 10px;
  letter-spacing: 0.04em;
  color: var(--accent);
  background: rgba(95, 227, 208, 0.08);
  border: 1px solid rgba(95, 227, 208, 0.22);
  border-radius: 7px;
}

.fact-body b {
  display: block;
  margin-bottom: 5px;
  font-size: 13.5px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--text);
}

.fact-body p {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--muted);
}

.intro-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 24px;
  font-family: var(--mono);
  font-size: 9px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--faint);
}

.meta-dot {
  width: 3px;
  height: 3px;
  background: var(--line-strong);
  border-radius: 50%;
}

/* =========================================================
   中部：运行时编排示意（宽屏填充左右留白）
   ========================================================= */
.viz {
  position: relative;
  display: flex;
  flex-direction: column;
  align-self: stretch;
  justify-content: space-between;
  justify-self: center;
  width: 280px;
  margin: 0;
  padding: 20px 18px 18px;
  background:
    radial-gradient(120% 78% at 50% 0%, rgba(95, 227, 208, 0.08), transparent 60%),
    linear-gradient(180deg, rgba(15, 30, 46, 0.5), rgba(8, 18, 30, 0.28));
  border: 1px solid rgba(152, 206, 236, 0.18);
  border-radius: 14px;
  box-shadow: 0 34px 80px -56px rgba(0, 0, 0, 0.85);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
}

.viz-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: var(--mono);
  font-size: 8.5px;
  letter-spacing: 0.18em;
  text-transform: uppercase;
  color: var(--faint);
}

.viz-pulse {
  width: 5px;
  height: 5px;
  background: var(--accent);
  border-radius: 50%;
  box-shadow: 0 0 8px rgba(95, 227, 208, 0.9);
  animation: pulse 2.4s ease-in-out infinite;
}

.viz-map {
  display: block;
  width: 100%;
  height: auto;
  margin: 12px 0 10px;
}

.viz-map rect:not(.viz-core) {
  fill: rgba(14, 28, 43, 0.84);
  stroke: rgba(152, 206, 236, 0.24);
  stroke-width: 1;
}

.viz-node-label text {
  font-family: "HarmonyOS Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif;
  font-size: 11px;
  fill: #d7e8f2;
}

.viz-node-label .viz-node-sub {
  font-family: var(--mono);
  font-size: 7.5px;
  letter-spacing: 0.12em;
  fill: #7ba7bd;
}

.viz-core {
  stroke: rgba(95, 227, 208, 0.55);
  stroke-width: 1;
  filter: drop-shadow(0 0 14px rgba(95, 227, 208, 0.16));
}

.viz-core-title {
  font-family: "Bahnschrift", "Microsoft YaHei", sans-serif;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.16em;
  fill: #eafcff;
}

.viz-core-sub {
  font-family: var(--mono);
  font-size: 7px;
  letter-spacing: 0.18em;
  fill: #6fd8c9;
}

.viz-dot {
  filter: drop-shadow(0 0 4px rgba(95, 227, 208, 0.85));
}

.viz-cap {
  margin: 0;
  font-size: 11px;
  line-height: 1.75;
  text-align: center;
  color: var(--muted);
}

/* =========================================================
   登录面板
   ========================================================= */
.panel {
  position: relative;
  padding: 36px 32px 26px;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 12px;
  box-shadow:
    0 40px 90px -50px rgba(0, 0, 0, 0.6),
    0 0 0 1px rgba(110, 231, 255, 0.06) inset,
    0 1px 0 rgba(255, 255, 255, 0.09) inset;
  backdrop-filter: blur(18px) saturate(140%);
  -webkit-backdrop-filter: blur(18px) saturate(140%);
}

.panel::before {
  content: '';
  position: absolute;
  top: -1px;
  right: 24px;
  left: 24px;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(95, 227, 208, 0.85), rgba(107, 184, 255, 0.6), transparent);
}

.corner {
  position: absolute;
  width: 14px;
  height: 14px;
  pointer-events: none;
  opacity: 0.75;
}

.corner--tl {
  top: -1px;
  left: -1px;
  border-top: 1px solid var(--accent);
  border-left: 1px solid var(--accent);
  border-top-left-radius: 12px;
}

.corner--br {
  right: -1px;
  bottom: -1px;
  border-right: 1px solid var(--accent);
  border-bottom: 1px solid var(--accent);
  border-bottom-right-radius: 12px;
}

.panel-head {
  margin-bottom: 28px;
}

.panel-kicker {
  margin: 0 0 10px;
  font-family: var(--mono);
  font-size: 9.5px;
  letter-spacing: 0.22em;
  text-transform: uppercase;
  color: var(--accent);
}

.panel-head h2 {
  margin: 0 0 6px;
  font-size: 23px;
  font-weight: 650;
  letter-spacing: 0.01em;
  color: var(--text);
}

.panel-sub {
  margin: 0;
  font-size: 12.5px;
  color: var(--muted);
}

/* 登录方式切换：发光线选项卡 */
.login-tabs {
  display: flex;
  gap: 26px;
  margin: 0 0 25px;
  border-bottom: 1px solid var(--line);
}

.login-tab {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 0 10px;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--muted);
  cursor: pointer;
  background: none;
  border: 0;
  transition: color 0.18s ease;

  .el-icon {
    opacity: 0.8;
  }

  &:hover {
    color: var(--text-soft);
  }

  &.active {
    font-weight: 600;
    color: var(--text);
  }

  &.active .el-icon {
    color: var(--accent);
  }

  &.active::after {
    content: '';
    position: absolute;
    right: 0;
    bottom: -1px;
    left: 0;
    height: 2px;
    background: linear-gradient(90deg, var(--accent), var(--accent-2));
    box-shadow: 0 0 12px rgba(95, 227, 208, 0.55);
  }
}

.form-panel {
  animation: panelIn 0.34s cubic-bezier(0.22, 0.9, 0.3, 1) both;

  :deep(.el-form-item) {
    margin-bottom: 20px;
  }
}

@keyframes panelIn {
  from {
    opacity: 0;
    transform: translateY(6px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

/* 输入框 */
.login-input {
  :deep(.el-input__wrapper) {
    height: 45px;
    padding: 0 12px;
    background: rgba(255, 255, 255, 0.065);
    border-radius: 6px;
    box-shadow: 0 0 0 1px var(--line) inset;
    transition: box-shadow 0.18s ease, background-color 0.18s ease;

    &:hover {
      background: rgba(255, 255, 255, 0.085);
      box-shadow: 0 0 0 1px var(--line-strong) inset;
    }

    &.is-focus {
      background: rgba(95, 227, 208, 0.08);
      box-shadow:
        0 0 0 1px rgba(95, 227, 208, 0.7) inset,
        0 0 18px rgba(95, 227, 208, 0.1);
    }
  }

  :deep(.el-input__inner) {
    font-size: 13.5px;
    color: var(--text);
    caret-color: var(--accent);

    &::placeholder {
      color: var(--faint);
    }
  }

  :deep(.el-input__prefix-inner) {
    color: var(--muted);
  }

  :deep(.el-input__password) {
    color: var(--muted);
  }
}

/* 验证码输入框内的「获取验证码」按钮 */
.code-input :deep(.el-input__suffix-inner) {
  padding-left: 12px;
  border-left: 1px solid var(--line);
}

.send-code-btn {
  padding: 0;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--accent);
  white-space: nowrap;
  cursor: pointer;
  background: none;
  border: 0;
  transition: color 0.18s ease;

  &:hover:not(:disabled) {
    color: #93f4e5;
  }

  &:disabled {
    color: var(--faint);
    cursor: not-allowed;
  }
}

/* 未配置短信网关时的调试验证码提示 */
.debug-hint {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  margin: 0 0 16px;
  font-size: 11.5px;
  color: #e8cd92;
  cursor: pointer;
  background: rgba(232, 205, 146, 0.08);
  border: 1px dashed rgba(232, 205, 146, 0.35);
  border-radius: 6px;
  transition: background-color 0.18s ease, border-color 0.18s ease;

  b {
    font-family: var(--mono);
    letter-spacing: 1.5px;
  }

  &:hover {
    background: rgba(232, 205, 146, 0.14);
    border-color: rgba(232, 205, 146, 0.6);
  }
}

.sms-btn {
  margin-top: 2px;
}

.login-hint.sms-hint {
  color: var(--muted);
}

/* 选项行 */
.options-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 6px 0 26px;

  :deep(.el-checkbox__label) {
    font-size: 12.5px;
    color: var(--text-soft);
  }

  :deep(.el-checkbox__inner) {
    background: rgba(255, 255, 255, 0.04);
    border: 1px solid var(--line-strong);
    border-radius: 4px;
  }

  :deep(.el-checkbox__input.is-checked .el-checkbox__inner) {
    background: var(--accent);
    border-color: var(--accent);
  }

  :deep(.el-checkbox__input.is-checked .el-checkbox__inner::after) {
    border-color: #04110e;
  }
}

.options-left {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}

.forgot-hint {
  flex: none;
  font-size: 11.5px;
  color: var(--faint);
}

/* 主按钮：青蓝冷光 */
.login-btn {
  --el-button-bg-color: #5fe3d0;
  --el-button-border-color: #5fe3d0;
  --el-button-text-color: #041310;
  --el-button-hover-bg-color: #7ff0dd;
  --el-button-hover-border-color: #7ff0dd;
  --el-button-hover-text-color: #041310;
  --el-button-active-bg-color: #4fcdbb;
  --el-button-active-border-color: #4fcdbb;

  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  height: 48px;
  font-size: 13.5px;
  font-weight: 650;
  letter-spacing: 0.14em;
  color: #041310;
  background: linear-gradient(135deg, #6ff0dc 0%, #4fb8ff 100%);
  border: 0;
  border-radius: 6px;
  box-shadow:
    0 12px 34px -16px rgba(95, 227, 208, 0.75),
    0 0 0 1px rgba(255, 255, 255, 0.16) inset;
  transition: filter 0.18s ease, box-shadow 0.18s ease;

  .btn-arrow {
    transition: transform 0.18s ease;
  }

  &:hover {
    filter: brightness(1.06);
    box-shadow:
      0 14px 40px -14px rgba(95, 227, 208, 0.85),
      0 0 0 1px rgba(255, 255, 255, 0.2) inset;

    .btn-arrow {
      transform: translateX(3px);
    }
  }

  &:active {
    filter: brightness(0.97);
  }
}

/* 分隔线 */
.divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 20px 0 16px;
  font-family: var(--mono);
  font-size: 9.5px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--faint);

  &::before,
  &::after {
    content: '';
    flex: 1;
    height: 1px;
    background: var(--line);
  }
}

/* LDAP / 单点登录按钮 */
.ldap-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  height: 42px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-soft);
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid var(--line);
  border-radius: 6px;
  transition: all 0.18s ease;

  &:hover {
    color: var(--text);
    background: rgba(110, 231, 255, 0.06);
    border-color: var(--line-strong);
  }
}

.sso-btn {
  color: #b7ecff;
  background: rgba(107, 184, 255, 0.08);
  border-color: rgba(107, 184, 255, 0.3);

  &:hover {
    color: #e7f8ff;
    background: rgba(107, 184, 255, 0.14);
    border-color: rgba(107, 184, 255, 0.55);
  }
}

/* 提示 */
.login-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 16px 0 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--muted);

  .el-icon {
    flex-shrink: 0;
  }

  &.ldap {
    color: #9fe8dd;
  }
}

/* 面板底栏 */
.panel-foot {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding-top: 18px;
  margin-top: 26px;
  font-family: var(--mono);
  font-size: 9.5px;
  letter-spacing: 0.14em;
  color: var(--faint);
  border-top: 1px solid var(--line);
}

/* =========================================================
   页面底栏
   ========================================================= */
.page-foot {
  position: absolute;
  right: 40px;
  bottom: 22px;
  left: 40px;
  z-index: 5;
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-family: var(--mono);
  font-size: 9px;
  letter-spacing: 0.16em;
  color: var(--faint);
}

/* =========================================================
   响应式
   ========================================================= */
/* 宽度不足时收起中部示意，回到「叙述 + 面板」布局 */
@media (width <= 1280px) {
  .login-main {
    grid-template-columns: minmax(0, 1fr) 408px;
    gap: clamp(56px, 6vw, 120px);
  }

  .viz {
    display: none;
  }
}

@media (width <= 1080px) {
  .login-main {
    grid-template-columns: minmax(0, 1fr) 390px;
    gap: 56px;
  }

  .intro h1 {
    font-size: 40px;
  }

  .orbits {
    right: -320px;
    opacity: 0.6;
  }
}

@media (width <= 900px) {
  .login-page {
    align-items: center;
    justify-content: flex-start;
    height: auto;
    min-height: 100dvh;
    padding: 96px 28px 56px;
    overflow-y: auto;
  }

  .login-main {
    grid-template-columns: 1fr;
    gap: 36px;
    width: min(520px, 100%);
  }

  .intro {
    max-width: none;
    justify-self: stretch;
  }

  .intro h1 {
    margin-bottom: 18px;
    font-size: 33px;
  }

  .kicker {
    margin-bottom: 18px;
  }

  .lead {
    margin-bottom: 8px;
    font-size: 13.5px;
    line-height: 1.85;
  }

  .facts,
  .intro-meta {
    display: none;
  }

  .site-head {
    padding: 22px 28px;
  }

  .head-meta {
    font-size: 8.5px;
  }

  .orbits {
    display: none;
  }

  .page-foot {
    position: static;
    display: flex;
    width: min(520px, 100%);
    margin-top: 32px;
  }
}

@media (width <= 560px) {
  .login-page {
    padding: 88px 20px 40px;
  }

  .site-head {
    padding: 18px 20px;
  }

  .brand-mark {
    width: 36px;
    height: 36px;
  }

  .brand-word {
    font-size: 16.5px;
  }

  .head-divider,
  .head-meta span:last-child {
    display: none;
  }

  .intro h1 {
    font-size: 28px;
    line-height: 1.38;
  }

  .panel {
    padding: 26px 20px 20px;
  }

  .panel::before {
    right: 20px;
    left: 20px;
  }

  .options-row {
    align-items: flex-start;
    flex-direction: column;
    gap: 8px;
  }

  .forgot-hint {
    font-size: 11px;
  }

  .page-foot {
    margin-top: 24px;
  }
}

/* 小屏高度：压缩留白，必要时允许滚动 */
@media (height <= 780px) and (min-width: 901px) {
  .login-page {
    padding-top: 92px;
    padding-bottom: 58px;
  }

  .intro h1 {
    margin-bottom: 18px;
    font-size: 40px;
  }

  .lead {
    margin-bottom: 24px;
    line-height: 1.8;
  }

  .facts li {
    padding: 11px 12px;
  }

  .intro-meta {
    margin-top: 16px;
  }

  .panel {
    padding: 30px 30px 24px;
  }

  .panel-head {
    margin-bottom: 22px;
  }
}

@media (height <= 700px) {
  .login-page {
    padding-top: 72px;
    padding-bottom: 30px;
    overflow-y: hidden;
  }

  .kicker {
    margin-bottom: 14px;
  }

  .intro h1 {
    margin-bottom: 12px;
    font-size: 32px;
    line-height: 1.24;
  }

  .lead {
    margin-bottom: 18px;
    font-size: 12.5px;
    line-height: 1.7;
  }

  .facts li {
    padding: 9px 10px;
  }

  .fact-body b {
    font-size: 12.5px;
  }

  .fact-body p {
    font-size: 10.5px;
    line-height: 1.5;
  }

  .intro-meta {
    display: none;
  }

  .page-foot {
    bottom: 12px;
  }
}

/* 极矮桌面窗口：进一步压缩，保持不滚动 */
@media (height <= 580px) {
  .login-page {
    padding-top: 66px;
    padding-bottom: 20px;
  }

  .intro h1 {
    font-size: 28px;
  }

  .lead {
    display: none;
  }

  .facts li {
    padding: 7px 9px;
  }

  .fact-body p {
    display: none;
  }
}

/* 尊重系统的减少动效设置 */
@media (prefers-reduced-motion: reduce) {
  .orbit,
  .scanline,
  .status-dot,
  .login-main,
  .form-panel,
  .viz-pulse {
    animation: none;
  }

  .viz-dot {
    display: none;
  }
}
</style>
