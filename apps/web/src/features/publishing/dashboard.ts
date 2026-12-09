import { IconSend } from '@tabler/icons-vue'

import type { DashboardPanel, DashboardStat } from '@/app/dashboard'

import { fetchSummary } from './api'
import PublishAttention from './components/PublishAttention.vue'

export const stats: DashboardStat[] = [
  {
    id: 'publish-attention',
    label: '待处理发布',
    icon: IconSend,
    tone: 'warning',
    order: 30,
    fetch: async (workspaceId) => (await fetchSummary(workspaceId)).attention,
    to: (workspaceId) => ({ name: 'publish', params: { workspaceId } }),
  },
]

export const panels: DashboardPanel[] = [{ id: 'publish-attention', title: '发布动态', order: 20, component: PublishAttention }]
