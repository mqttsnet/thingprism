import { IconDevices } from '@tabler/icons-vue'

import type { AttentionSource, DashboardPanel, DashboardStat } from '@/app/dashboard'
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

export const attention: AttentionSource[] = [
  {
    id: 'variants',
    order: 30,
    minRole: 'editor',
    async fetch(workspaceId) {
      const page = await unwrap(
        api.GET('/api/workspaces/{workspace_id}/variants', {
          params: { path: { workspace_id: workspaceId }, query: { attention: true, limit: 1 } },
        }),
      )
      if (!page.total) return []
      return [
        {
          id: 'variants-attention',
          label: `${page.total} 份平台稿需要处理`,
          hint: '母稿有更新，或有平台会拒收的问题',
          count: page.total,
          tone: 'warning',
          action: '去修改',
          to: { name: 'variants', params: { workspaceId }, query: { attention: '1' } },
        },
      ]
    },
  },
]

export const panels: DashboardPanel[] = [{ id: 'variants-attention', title: '待处理的平台稿', order: 15, component: VariantsAttention }]
