import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'gateway',
    name: 'gateway',
    component: () => import('./pages/GatewayPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.gateway', icon: 'gate', order: 80 } },
  },
]

export default routes
