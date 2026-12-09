import { IconBellRinging, IconMail } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'mail',
    name: 'settings-mail',
    component: () => import('./pages/MailSettingsPage.vue'),
    meta: {
      settings: {
        group: 'workspace',
        label: '邮件服务',
        order: 30,
        icon: IconMail,
        minRole: 'admin',
        description: '用你的邮箱发邀请和重要通知。邮件只经过这里填写的发信服务器。',
      },
    },
  },
  {
    path: 'notifications',
    name: 'settings-notifications',
    component: () => import('./pages/NotificationsPage.vue'),
    meta: {
      settings: {
        group: 'personal',
        label: '邮件通知',
        order: 10,
        icon: IconBellRinging,
        description: '哪些事情发邮件提醒你。几分钟内的提醒合成一封。',
      },
    },
  },
]

export default routes
