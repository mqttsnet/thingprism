import type { RouteRecordRaw } from 'vue-router'

import { useProxyHealth } from './health'

const routes: RouteRecordRaw[] = [
  {
    path: 'proxies',
    name: 'proxies',
    component: () => import('./pages/ProxiesPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.proxies', icon: 'globe', order: 40, status: useProxyHealth } },
  },
]

export default routes
