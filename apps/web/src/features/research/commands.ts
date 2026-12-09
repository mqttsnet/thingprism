import { IconBookmarks, IconFileUpload, IconLink, IconNote } from '@tabler/icons-vue'

import type { Command, SearchProvider } from '@/app/commands'
import { api, unwrap } from '@/shared/api/client'
import { handOff } from '@/shared/lib/handoff'

import { SOURCE_ACCEPT } from './api'

/** Key under which the 上传资料文件 command hands the chosen files to the sources page. */
export const SOURCE_UPLOAD_HANDOFF = 'source-upload'

const commands: Command[] = [
  {
    id: 'new-link-source',
    label: '保存网页链接',
    group: 'create',
    icon: IconLink,
    hint: '存为资料，可摘录',
    keywords: ['资料', '网址', 'url', 'link', '收藏'],
    minRole: 'editor',
    order: 30,
    to: ({ workspaceId }) => ({ name: 'sources', params: { workspaceId }, query: { new: 'link' } }),
  },
  {
    id: 'new-note-source',
    label: '记一条笔记',
    group: 'create',
    icon: IconNote,
    keywords: ['资料', '笔记', 'note', '灵感'],
    minRole: 'editor',
    order: 31,
    to: ({ workspaceId }) => ({ name: 'sources', params: { workspaceId }, query: { new: 'note' } }),
  },
  {
    id: 'upload-source-file',
    label: '上传资料文件',
    group: 'action',
    icon: IconFileUpload,
    hint: 'PDF、Word、Markdown、网页、文本',
    keywords: ['资料', 'pdf', 'docx', 'word', 'upload'],
    minRole: 'editor',
    order: 32,
    async run({ workspaceId, router, pickFiles }) {
      const files = await pickFiles({ accept: SOURCE_ACCEPT })
      if (!files.length) return
      handOff(SOURCE_UPLOAD_HANDOFF, files)
      await router.push({ name: 'sources', params: { workspaceId }, query: { upload: String(Date.now()) } })
    },
  },
]

export const search: SearchProvider = {
  id: 'sources',
  label: '资料',
  icon: IconBookmarks,
  order: 30,
  async search(workspaceId, q) {
    const page = await unwrap(
      api.GET('/api/workspaces/{workspace_id}/sources', {
        params: { path: { workspace_id: workspaceId }, query: { q, limit: 5 } },
      }),
    )
    return page.items.map((source) => ({
      id: source.id,
      label: source.title || source.url || '未命名资料',
      hint: source.kind === 'link' ? '网页' : source.kind === 'note' ? '笔记' : '文件',
      to: { name: 'sources', params: { workspaceId }, query: { open: source.id } },
    }))
  },
}

export default commands
