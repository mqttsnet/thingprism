import type { AttentionSource } from '@/app/dashboard'
import { api, unwrap } from '@/shared/api/client'

export const attention: AttentionSource[] = [
  {
    id: 'agent',
    order: 15,
    minRole: 'editor',
    fetch: async (workspaceId) => {
      const waiting = await unwrap(
        api.GET('/api/workspaces/{workspace_id}/agent/waiting', { params: { path: { workspace_id: workspaceId } } }),
      )
      if (!waiting) return []
      return [
        {
          id: 'agent-waiting',
          label: `${waiting} 个 AI 操作等你确认`,
          hint: '确认后 AI 任务才会继续',
          count: waiting,
          tone: 'warning',
          action: '去确认',
          to: { name: 'agent', params: { workspaceId }, query: { status: 'waiting' } },
        },
      ]
    },
  },
]
