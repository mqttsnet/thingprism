import { IconMessagePlus } from '@tabler/icons-vue'

import type { Command } from '@/app/commands'

const commands: Command[] = [
  {
    id: 'new-conversation',
    label: '新建 AI 对话',
    group: 'create',
    icon: IconMessagePlus,
    hint: '提问、写提纲、基于资料写初稿',
    keywords: ['ai', '助手', '对话', 'chat', 'assistant'],
    minRole: 'editor',
    order: 40,
    to: ({ workspaceId }) => ({ name: 'assistant', params: { workspaceId }, query: { new: String(Date.now()) } }),
  },
]

export default commands
