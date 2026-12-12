import { IconBellRinging, IconMail, IconSpeakerphone, IconWorldUpload } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'notifications',
    name: 'notifications',
    component: () => import('./pages/InboxPage.vue'),
    meta: { title: '通知' },
  },
  {
    path: 'notifications',
    name: 'settings-notifications',
    component: () => import('./pages/NotificationsPage.vue'),
    meta: {
      settings: {
        group: 'personal',
        label: '通知',
        order: 10,
        icon: IconBellRinging,
        description: '哪些事情实时提醒你、哪些发邮件，以及这台设备的系统通知。',
      },
    },
  },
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
    path: 'announcements',
    name: 'settings-announcements',
    component: () => import('./pages/AnnouncementsPage.vue'),
    meta: {
      settings: {
        group: 'workspace',
        label: '公告',
        order: 35,
        icon: IconSpeakerphone,
        minRole: 'admin',
        description: '给工作区成员发公告：工作台公告栏、页面顶部横幅或打开时弹窗。',
      },
    },
  },
  {
    path: 'system-announcements',
    name: 'settings-system-announcements',
    component: () => import('./pages/SystemAnnouncementsPage.vue'),
    meta: {
      settings: {
        group: 'platform',
        label: '系统公告',
        order: 60,
        icon: IconWorldUpload,
        platformRole: 'superadmin',
        description: '发给这台服务器上所有用户的公告，在每个工作区都能看到。',
      },
    },
  },
]

export default routes
