import { IconDevices, IconListCheck } from '@tabler/icons-vue'

import type { Command, SearchProvider } from '@/app/commands'
import { api, unwrap } from '@/shared/api/client'

const commands: Command[] = [
  {
    id: 'variants-attention',
    label: '查看待处理的平台稿',
    group: 'action',
    icon: IconListCheck,
    hint: '母稿有更新或不符合平台规则的',
    keywords: ['平台稿', '待处理', '小红书', '抖音', '快手', '闲鱼'],
    order: 30,
    to: ({ workspaceId }) => ({ name: 'variants', params: { workspaceId }, query: { attention: '1' } }),
  },
]

export const search: SearchProvider = {
  id: 'variants',
  label: '平台稿',
  icon: IconDevices,
  order: 15,
  async search(workspaceId, q) {
    const page = await unwrap(
      api.GET('/api/workspaces/{workspace_id}/variants', {
        params: { path: { workspace_id: workspaceId }, query: { q, limit: 5 } },
      }),
    )
    return page.items.map((item) => ({
      id: item.document_id,
      label: item.title || item.work_title || '未命名',
      hint: item.work_title ? `《${item.work_title}》` : undefined,
      to: { name: 'variant-editor', params: { workspaceId, workId: item.work_id, documentId: item.document_id } },
    }))
  },
}

export default commands
