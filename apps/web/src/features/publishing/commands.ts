import { IconAlertTriangle, IconCalendarEvent, IconSend } from '@tabler/icons-vue'

import type { Command, SearchProvider } from '@/app/commands'

import { fetchJobs } from './api'

const commands: Command[] = [
  {
    id: 'publish-attention',
    label: '处理需要人工的发布',
    group: 'action',
    icon: IconAlertTriangle,
    hint: '核对结果、补完或重试',
    keywords: ['发布', '失败', '核对', '验证', 'fabu'],
    order: 40,
    to: ({ workspaceId }) => ({ name: 'publish', params: { workspaceId } }),
  },
  {
    id: 'publish-calendar',
    label: '查看排期日历',
    group: 'action',
    icon: IconCalendarEvent,
    keywords: ['定时', '排期', '日历', 'calendar'],
    order: 41,
    to: ({ workspaceId }) => ({ name: 'publish-calendar', params: { workspaceId } }),
  },
]

export const search: SearchProvider = {
  id: 'publish',
  label: '发布',
  icon: IconSend,
  order: 30,
  async search(workspaceId, q) {
    const page = await fetchJobs(workspaceId, { view: 'all', q, limit: 5 })
    return page.items.map((job) => ({
      id: job.id,
      label: job.title || job.work_title || '无标题',
      hint: `${job.account_name} · ${job.status_label}`,
      to: { name: 'publish', params: { workspaceId }, query: { view: 'all', job: job.id } },
    }))
  },
}

export default commands
