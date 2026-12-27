import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'operations',
    name: 'settings-operations',
    component: () => import('./pages/OperationsPage.vue'),
    meta: { settings: { group: 'pages', label: 'audit.title', icon: 'list', order: 30, minRole: 'admin', ownHeading: true } },
  },
]

export default routes
