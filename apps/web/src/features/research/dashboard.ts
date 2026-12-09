import { IconBookmarks } from '@tabler/icons-vue'

import type { DashboardStat, SetupStep } from '@/app/dashboard'
import { api, unwrap } from '@/shared/api/client'

async function countSources(workspaceId: string): Promise<number> {
  const page = await unwrap(
    api.GET('/api/workspaces/{workspace_id}/sources', { params: { path: { workspace_id: workspaceId }, query: { limit: 1 } } }),
  )
  return page.total
}

export const stats: DashboardStat[] = [
  {
    id: 'sources',
    label: '资料',
    icon: IconBookmarks,
    tone: 'success',
    order: 30,
    fetch: countSources,
    to: (workspaceId) => ({ name: 'sources', params: { workspaceId } }),
  },
]

export const steps: SetupStep[] = [
  {
    id: 'first-source',
    label: '收集一条资料',
    hint: '网页、文件或笔记，写作时让 AI 引用',
    order: 40,
    doneBy: 'editor',
    check: async (workspaceId) => (await countSources(workspaceId)) > 0,
    action: { label: '保存链接', command: 'new-link-source' },
  },
]
