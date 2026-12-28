import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'logs',
    name: 'settings-logs',
    component: () => import('./pages/LogsPage.vue'),
    meta: { settings: { group: 'pages', label: 'nav.logs', icon: 'list', order: 30, minRole: 'member', ownHeading: true } },
  },
]

export default routes
