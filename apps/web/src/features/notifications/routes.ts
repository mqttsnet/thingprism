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
]

export default routes
