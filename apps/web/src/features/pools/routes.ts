import type { RouteRecordRaw } from 'vue-router'

import { usePoolHealth } from './health'

const routes: RouteRecordRaw[] = [
  {
    path: 'pools',
    name: 'pools',
    component: () => import('./pages/PoolsPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.pools', icon: 'pool', order: 30, status: usePoolHealth } },
  },
]

export default routes
