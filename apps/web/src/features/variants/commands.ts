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

/** Platform names by id, fetched once per workspace: the catalog only changes with a new server. */
const platformNames = new Map<string, Promise<Map<string, string>>>()

function namesFor(workspaceId: string): Promise<Map<string, string>> {
  let names = platformNames.get(workspaceId)
  if (!names) {
    names = unwrap(api.GET('/api/workspaces/{workspace_id}/platforms', { params: { path: { workspace_id: workspaceId } } }))
      .then((platforms) => new Map(platforms.map((p) => [p.id, p.name])))
      .catch(() => {
        platformNames.delete(workspaceId)
        return new Map<string, string>()
      })
    platformNames.set(workspaceId, names)
  }
  return names
}

export const search: SearchProvider = {
  id: 'variants',
  label: '平台稿',
  icon: IconDevices,
  order: 15,
  async search(workspaceId, q) {
    const [page, names] = await Promise.all([
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/variants', {
          params: { path: { workspace_id: workspaceId }, query: { q, limit: 5 } },
        }),
      ),
      namesFor(workspaceId),
    ])
    // One work usually has a version per platform under the same title: name the platform.
    return page.items.map((item) => ({
      id: item.document_id,
      label: `${names.get(item.platform) ?? item.platform} · ${item.title || item.work_title || '未命名'}`,
      hint: item.work_title ? `《${item.work_title}》` : undefined,
      to: { name: 'variant-editor', params: { workspaceId, workId: item.work_id, documentId: item.document_id } },
    }))
  },
}

export default commands
