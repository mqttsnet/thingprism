import { IconBooks, IconFilePlus } from '@tabler/icons-vue'

import type { Command, SearchProvider } from '@/app/commands'
import { api, unwrap } from '@/shared/api/client'

import { createWork } from './api'

const commands: Command[] = [
  {
    id: 'new-work',
    label: '新建作品',
    group: 'create',
    icon: IconFilePlus,
    hint: '图文作品，自动保存',
    keywords: ['写作', '文章', '创作', 'new', 'work'],
    minRole: 'editor',
    order: 10,
    async run({ workspaceId, router }) {
      const work = await createWork(workspaceId)
      await router.push({ name: 'editor', params: { workspaceId, workId: work.id } })
    },
  },
]

export const search: SearchProvider = {
  id: 'works',
  label: '作品',
  icon: IconBooks,
  order: 10,
  async search(workspaceId, q) {
    const page = await unwrap(
      api.GET('/api/workspaces/{workspace_id}/works', {
        params: { path: { workspace_id: workspaceId }, query: { q, limit: 5 } },
      }),
    )
    return page.items.map((work) => ({
      id: work.id,
      label: work.title || '未命名作品',
      hint: work.summary?.slice(0, 24) || undefined,
      to: { name: 'work', params: { workspaceId, workId: work.id } },
    }))
  },
}

export default commands
