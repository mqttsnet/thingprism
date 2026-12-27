import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'notifications',
    name: 'notifications',
    component: () => import('./pages/InboxPage.vue'),
    meta: { title: 'notifications.title' },
  },
  {
    path: 'notifications',
    name: 'settings-notifications',
    component: () => import('./pages/NotificationsPage.vue'),
    meta: { settings: { group: 'app', label: 'notifications.title', icon: 'bell', order: 20, ownHeading: true } },
  },
  {
    path: 'mail',
    name: 'settings-mail',
    component: () => import('./pages/MailSettingsPage.vue'),
    meta: { settings: { group: 'platform', label: 'notifications.mail.title', icon: 'open', order: 60, minRole: 'admin' } },
  },
  {
    path: 'announcements',
    name: 'settings-announcements',
    component: () => import('./pages/AnnouncementsPage.vue'),
    meta: { settings: { group: 'platform', label: 'notifications.announcements', icon: 'file', order: 70, minRole: 'admin' } },
  },
  {
    path: 'system-announcements',
    name: 'settings-system-announcements',
    component: () => import('./pages/SystemAnnouncementsPage.vue'),
    meta: { settings: { group: 'platform', label: 'notifications.systemAnnouncement', icon: 'server', order: 80, platformRole: 'superadmin' } },
  },
]

export default routes
