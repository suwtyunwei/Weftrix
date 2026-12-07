import { createRouter, createWebHistory } from 'vue-router'
const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'Login',
      component: () => import('@/views/login/LoginView.vue'),
      meta: { title: '登录', public: true }
    },
    // 网页嵌入助手：独立页面（iframe 内使用），不经过平台布局与登录
    {
      path: '/embed',
      name: 'AgentEmbed',
      component: () => import('@/views/embed/EmbedChatView.vue'),
      meta: { title: 'AI 助手', public: true }
    },
    {
      path: '/',
      component: () => import('@/layout/AppLayout.vue'),
      redirect: '/chat',
      children: [
        {
          path: 'chat',
          name: 'Chat',
          component: () => import('@/views/chat/ChatView.vue'),
          meta: { title: '对话', icon: 'ChatDotRound' }
        },
        {
          path: 'agents',
          name: 'AgentList',
          component: () => import('@/views/agents/AgentListView.vue'),
          meta: { title: '我的智能体', icon: 'MagicStick' }
        },
        {
          path: 'agents/create',
          name: 'AgentStudio',
          component: () => import('@/views/agents/AgentStudioView.vue'),
          meta: { title: '一键生成', icon: 'MagicStick' }
        },
        {
          path: 'agents/:agentId/experience',
          name: 'AgentExperience',
          component: () => import('@/views/agents/AgentExperienceView.vue'),
          meta: { title: '智能体体验', icon: 'ChatDotRound' }
        },
        {
          path: 'agents/:agentId/publish',
          name: 'AgentPublish',
          component: () => import('@/views/agents/AgentPublishView.vue'),
          meta: { title: '发布与集成', icon: 'Promotion' }
        },
        {
          path: 'memory-center',
          name: 'MemoryCenter',
          component: () => import('@/views/memory/MemoryCenterView.vue'),
          meta: { title: '记忆中心', icon: 'Collection' }
        },
        {
          path: 'history',
          name: 'History',
          component: () => import('@/views/history/HistoryView.vue'),
          meta: { title: '会话历史', icon: 'Clock' }
        },
        {
          path: 'traces',
          name: 'Traces',
          component: () => import('@/views/traces/TracesView.vue'),
          meta: { title: '运行轨迹', icon: 'Timer' }
        },
        {
          path: 'scheduled-tasks',
          name: 'ScheduledTasks',
          component: () => import('@/views/scheduled/ScheduledTasksView.vue'),
          meta: { title: '定时任务', icon: 'AlarmClock' }
        },
        {
          path: 'agent-teams',
          name: 'AgentTeamsBoard',
          component: () => import('@/views/agentTeams/AgentTeamsBoardView.vue'),
          meta: { title: '多 Agent 协作', icon: 'Share' }
        },
        {
          path: 'agent-teams/:teamId/member/:memberName',
          name: 'AgentTeamMemberSession',
          component: () => import('@/views/agentTeams/MemberSessionView.vue'),
          meta: { title: '成员会话', icon: 'ChatDotRound' }
        },
        {
          path: 'audit',
          name: 'Audit',
          component: () => import('@/views/audit/AuditView.vue'),
          meta: { title: '系统审计', icon: 'DocumentChecked' }
        },
        {
          path: 'profile',
          name: 'Profile',
          component: () => import('@/views/profile/ProfileView.vue'),
          meta: { title: '个人中心', icon: 'User' }
        }
      ]
    },
    // 已删除/不存在路径统一回首页
    {
      path: '/:pathMatch(.*)*',
      redirect: '/chat'
    }
  ]
})

// 登录守卫：无令牌一律跳转登录页（携带原目标路径）
router.beforeEach((to) => {
  const token = localStorage.getItem('aiops_token')
  if (!token && !to.meta.public) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (token && to.path === '/login') {
    return { path: '/chat' }
  }
  return true
})

export default router
