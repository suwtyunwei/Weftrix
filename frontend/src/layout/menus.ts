import {
  AlarmClock,
  Box,
  ChatDotRound,
  Clock,
  Collection,
  Connection,
  Cpu,
  DocumentChecked,
  Files,
  FolderOpened,
  Iphone,
  Key,
  Link,
  MagicStick,
  Monitor,
  Opportunity,
  Setting,
  Share,
  Timer,
  Upload,
  UserFilled
} from '@element-plus/icons-vue'
import type { Component } from 'vue'

export interface MenuChild {
  path: string
  title: string
}

export interface MenuItem {
  path: string
  title: string
  icon: Component
  /** 子菜单：侧边栏中缩进展示，便于把同类页面收在一个入口下 */
  children?: MenuChild[]
}

export interface MenuGroup {
  title: string
  items: MenuItem[]
}

export interface SettingsItem {
  key: string
  title: string
  icon: Component
  /** 需要的权限码；为空表示登录即可见，超级管理员（*）全部可见 */
  permission?: string
}

export interface SettingsGroup {
  title: string
  items: SettingsItem[]
}

/** 侧边栏主菜单：只保留高频工作台入口，其余配置统一收进「设置」 */
export const menuGroups: MenuGroup[] = [
  {
    title: '工作台',
    items: [
      { path: '/chat', title: '对话', icon: ChatDotRound },
      {
        path: '/agents/create',
        title: '智能体工坊',
        icon: MagicStick,
        children: [
          { path: '/agents/create', title: '一键生成' },
          { path: '/agents', title: '我的智能体' }
        ]
      },
      { path: '/memory-center', title: '记忆中心', icon: Collection },
      { path: '/history', title: '会话历史', icon: Clock },
      { path: '/traces', title: '运行轨迹', icon: Timer },
      { path: '/scheduled-tasks', title: '定时任务', icon: AlarmClock },
      { path: '/agent-teams', title: '多 Agent 协作', icon: Share },
      { path: '/audit', title: '系统审计', icon: DocumentChecked }
    ]
  }
]

/** 设置对话框内的分区导航 */
export const settingsGroups: SettingsGroup[] = [
  {
    title: '智能体',
    items: [
      { key: 'suggest', title: '问题推荐', icon: Opportunity, permission: 'knowledge_base.manage' }
    ]
  },
  {
    title: '能力集成',
    items: [
      { key: 'mcp', title: 'MCP 客户端', icon: Connection, permission: 'mcp.manage' },
      { key: 'mcp-server', title: 'MCP 服务端', icon: Monitor, permission: 'mcp.manage' },
      { key: 'plugins', title: '插件安装', icon: Box, permission: 'plugins.manage' },
      { key: 'knowledge-base', title: '知识库', icon: Files, permission: 'knowledge_base.manage' },
      { key: 'agent-teams', title: '多 Agent 协作', icon: Share, permission: 'agent_teams.manage' }
    ]
  },
  {
    title: '会话',
    items: [
      { key: 'sessions-archive', title: '会话归档管理', icon: FolderOpened, permission: 'sessions.read' },
      { key: 'memory', title: '记忆', icon: Collection }
    ]
  },
  {
    title: '安全与权限',
    items: [
      { key: 'ldap', title: 'LDAP', icon: Key, permission: 'ldap.manage' },
      { key: 'oidc', title: 'OIDC', icon: Key, permission: 'oidc.manage' },
      { key: 'sms', title: '短信平台', icon: Iphone, permission: 'sms.manage' },
      { key: 'rbac', title: '权限管理', icon: UserFilled, permission: 'rbac.manage' }
    ]
  },
  {
    title: '平台配置',
    items: [
      { key: 'models', title: '模型配置', icon: Cpu, permission: 'models.manage' },
      { key: 'presets', title: 'Agent 预设', icon: Collection, permission: 'presets.manage' },
      { key: 'skills', title: '技能', icon: MagicStick, permission: 'skills.manage' },
      { key: 'runtime', title: '运行时', icon: Cpu, permission: 'plugins.manage' },
      { key: 'dsh-upgrade', title: 'DSH 升级', icon: Upload, permission: 'plugins.manage' },
      { key: 'openapi', title: '开放平台 API', icon: Link }
    ]
  }
]

/** 侧边栏底部的设置入口（点击打开设置对话框） */
export const settingsEntry: { title: string; icon: Component } = {
  title: '设置',
  icon: Setting
}

export function groupOf(path: string): string {
  return menuGroups.find((group) => group.items.some((item) => item.path === path))?.title ?? ''
}
