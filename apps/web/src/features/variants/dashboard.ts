import { IconDevices } from '@tabler/icons-vue'

import type { DashboardPanel, DashboardStat } from '@/app/dashboard'
import { api, unwrap } from '@/shared/api/client'

import VariantsAttention from './components/VariantsAttention.vue'

export const stats: DashboardStat[] = [
  {
    id: 'variants',
    label: '平台稿',
    icon: IconDevices,
    tone: 'secondary',
    order: 15,
    async fetch(workspaceId) {
      const page = await unwrap(
        api.GET('/api/workspaces/{workspace_id}/variants', { params: { path: { workspace_id: workspaceId }, query: { limit: 1 } } }),
      )
      return page.total
    },
    to: (workspaceId) => ({ name: 'variants', params: { workspaceId } }),
  },
]

export const panels: DashboardPanel[] = [{ id: 'variants-attention', title: '待处理的平台稿', order: 15, component: VariantsAttention }]
