import { IconCalendarRepeat, IconPlugConnected, IconRobot } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'agent',
    name: 'agent',
    component: () => import('./pages/AgentPage.vue'),
    meta: { nav: { section: 'agent', label: '全部任务', order: 10, icon: IconRobot, minRole: 'editor' } },
  },
  {
    path: 'agent/schedules',
    name: 'agent-schedules',
    component: () => import('./pages/SchedulesPage.vue'),
    meta: { nav: { section: 'agent', label: '定时任务', order: 20, icon: IconCalendarRepeat, minRole: 'editor' } },
  },
  {
    path: 'agent/:taskId',
    name: 'agent-task',
    component: () => import('./pages/TaskPage.vue'),
    meta: { navParent: 'agent', title: 'AI 任务' },
  },
  {
    path: 'mcp',
    name: 'settings-mcp',
    component: () => import('./pages/McpSettingsPage.vue'),
    meta: {
      settings: {
        group: 'personal',
        label: 'MCP 与令牌',
        order: 20,
        icon: IconPlugConnected,
        description: '让 Claude、Cursor 等 AI 客户端通过 MCP 使用 ThingPrism，权限和你一样。',
      },
    },
  },
]

export default routes
