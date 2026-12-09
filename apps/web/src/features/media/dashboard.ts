import { IconPhoto } from '@tabler/icons-vue'

import type { DashboardStat, SetupStep } from '@/app/dashboard'
import { api, unwrap } from '@/shared/api/client'

async function countAssets(workspaceId: string): Promise<number> {
  const page = await unwrap(
    api.GET('/api/workspaces/{workspace_id}/assets', { params: { path: { workspace_id: workspaceId }, query: { limit: 1 } } }),
  )
  return page.total
}

export const stats: DashboardStat[] = [
  {
    id: 'assets',
    label: '素材',
    icon: IconPhoto,
    tone: 'secondary',
    order: 20,
    fetch: countAssets,
    to: (workspaceId) => ({ name: 'media', params: { workspaceId } }),
  },
]

export const steps: SetupStep[] = [
  {
    id: 'first-asset',
    label: '上传素材',
    hint: '图片和视频可以被多篇作品复用',
    order: 30,
    doneBy: 'editor',
    check: async (workspaceId) => (await countAssets(workspaceId)) > 0,
    action: { label: '上传', command: 'upload-assets' },
  },
]
