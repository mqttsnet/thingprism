import { IconBooks } from '@tabler/icons-vue'

import type { DashboardPanel, DashboardStat, SetupStep } from '@/app/dashboard'
import { api, unwrap } from '@/shared/api/client'

import RecentWorks from './components/RecentWorks.vue'

async function countWorks(workspaceId: string): Promise<number> {
  const page = await unwrap(
    api.GET('/api/workspaces/{workspace_id}/works', { params: { path: { workspace_id: workspaceId }, query: { limit: 1 } } }),
  )
  return page.total
}

export const stats: DashboardStat[] = [
  {
    id: 'works',
    label: '作品',
    icon: IconBooks,
    tone: 'primary',
    order: 10,
    fetch: countWorks,
    to: (workspaceId) => ({ name: 'works', params: { workspaceId } }),
  },
]

export const steps: SetupStep[] = [
  {
    id: 'first-work',
    label: '写第一篇作品',
    hint: '编辑器自动保存，随时可以导出',
    order: 20,
    doneBy: 'editor',
    waitingHint: '编辑写好作品后会出现在这里',
    check: async (workspaceId) => (await countWorks(workspaceId)) > 0,
    action: { label: '新建作品', command: 'new-work' },
  },
]

export const panels: DashboardPanel[] = [
  { id: 'recent-works', title: '继续编辑', order: 10, wide: true, component: RecentWorks },
]
