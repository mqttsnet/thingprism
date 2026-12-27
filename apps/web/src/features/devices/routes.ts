import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'devices',
    name: 'settings-devices',
    component: () => import('./pages/DevicesPage.vue'),
    meta: { settings: { group: 'pages', label: 'nav.devices', icon: 'pc', order: 10, ownHeading: true } },
  },
]

export default routes
