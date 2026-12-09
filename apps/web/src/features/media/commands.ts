import { IconPhoto, IconUpload } from '@tabler/icons-vue'

import type { Command, SearchProvider } from '@/app/commands'
import { api, unwrap } from '@/shared/api/client'
import { handOff } from '@/shared/lib/handoff'

/** Key under which the 上传素材 command hands the chosen files to the media page. */
export const UPLOAD_HANDOFF = 'media-upload'

const commands: Command[] = [
  {
    id: 'upload-assets',
    label: '上传素材',
    group: 'create',
    icon: IconUpload,
    hint: '图片或视频',
    keywords: ['图片', '视频', '照片', 'upload', 'image', 'video'],
    minRole: 'editor',
    order: 20,
    async run({ workspaceId, router, pickFiles }) {
      const files = await pickFiles({ accept: 'image/*,video/*' })
      if (!files.length) return
      handOff(UPLOAD_HANDOFF, files)
      await router.push({ name: 'media', params: { workspaceId }, query: { upload: String(Date.now()) } })
    },
  },
]

export const search: SearchProvider = {
  id: 'assets',
  label: '素材',
  icon: IconPhoto,
  order: 20,
  async search(workspaceId, q) {
    const page = await unwrap(
      api.GET('/api/workspaces/{workspace_id}/assets', {
        params: { path: { workspace_id: workspaceId }, query: { q, limit: 5 } },
      }),
    )
    return page.items.map((asset) => ({
      id: asset.id,
      label: asset.name,
      hint: asset.kind === 'image' ? '图片' : '视频',
      to: { name: 'media', params: { workspaceId }, query: { q: asset.name } },
    }))
  },
}

export default commands
