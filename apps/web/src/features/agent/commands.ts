import { IconCalendarRepeat, IconPlugConnected, IconRobot } from '@tabler/icons-vue'

import type { Command } from '@/app/commands'

const commands: Command[] = [
  {
    id: 'new-agent-task',
    label: '新建 AI 任务',
    group: 'create',
    icon: IconRobot,
    hint: '说出要做的事，AI 用 ThingPrism 的功能去完成',
    keywords: ['ai', 'agent', '智能体', '自动化', '任务', '巡检'],
    minRole: 'editor',
    order: 45,
    to: ({ workspaceId }) => ({ name: 'agent', params: { workspaceId }, query: { new: String(Date.now()) } }),
  },
  {
    id: 'agent-schedules',
    label: '定时 AI 任务',
    group: 'action',
    icon: IconCalendarRepeat,
    keywords: ['定时', '每天', '巡检', 'schedule'],
    minRole: 'editor',
    to: ({ workspaceId }) => ({ name: 'agent-schedules', params: { workspaceId } }),
  },
  {
    id: 'mcp',
    label: 'MCP 与访问令牌',
    group: 'action',
    icon: IconPlugConnected,
    keywords: ['mcp', 'claude', 'cursor', 'token', '令牌', '接入'],
    to: ({ workspaceId }) => ({ name: 'settings-mcp', params: { workspaceId } }),
  },
]

export default commands
