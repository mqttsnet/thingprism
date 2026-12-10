import { IconTableImport, IconUserCircle, IconUserPlus } from '@tabler/icons-vue'

import type { Command, SearchProvider } from '@/app/commands'
import { api, unwrap } from '@/shared/api/client'

const commands: Command[] = [
  {
    id: 'new-account',
    label: '添加平台账号',
    group: 'create',
    icon: IconUserPlus,
    hint: '添加并登录小红书、抖音、快手或闲鱼账号',
    keywords: ['账号', '登录', 'account', 'zhanghao'],
    order: 60,
    minRole: 'admin',
    to: ({ workspaceId }) => ({ name: 'accounts', params: { workspaceId }, query: { add: '1' } }),
  },
  {
    id: 'import-accounts',
    label: '批量添加平台账号',
    group: 'action',
    icon: IconTableImport,
    hint: '从表格粘贴或选择 CSV 文件，一次添加多个账号',
    keywords: ['账号', '批量', '导入', '表格', 'csv', 'import', 'piliang'],
    order: 61,
    minRole: 'admin',
    to: ({ workspaceId }) => ({ name: 'accounts', params: { workspaceId }, query: { import: '1' } }),
  },
]

export const search: SearchProvider = {
  id: 'accounts',
  label: '平台账号',
  icon: IconUserCircle,
  order: 40,
  async search(workspaceId, q) {
    const list = await unwrap(api.GET('/api/workspaces/{workspace_id}/accounts', { params: { path: { workspace_id: workspaceId } } }))
    const needle = q.trim().toLowerCase()
    return list
      .filter((a) => a.name.toLowerCase().includes(needle) || a.tags.some((t) => t.toLowerCase().includes(needle)))
      .slice(0, 5)
      .map((a) => ({ id: a.id, label: a.name, hint: a.status_label, to: { name: 'accounts', params: { workspaceId }, query: { q: a.name } } }))
  },
}

export default commands
