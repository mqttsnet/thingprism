import { IconBell, IconSpeakerphone } from '@tabler/icons-vue'

import type { Command } from '@/app/commands'

const commands: Command[] = [
  {
    id: 'notifications',
    label: '通知中心',
    group: 'action',
    icon: IconBell,
    keywords: ['通知', '消息', '提醒', '未读', 'inbox', 'notification'],
    to: ({ workspaceId }) => ({ name: 'notifications', params: { workspaceId } }),
  },
  {
    id: 'new-announcement',
    label: '发布公告',
    group: 'action',
    icon: IconSpeakerphone,
    keywords: ['公告', '通知全员', '维护', 'announcement'],
    minRole: 'admin',
    to: ({ workspaceId }) => ({ name: 'settings-announcements', params: { workspaceId }, query: { new: '1' } }),
  },
]

export default commands
