import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'proxies',
    name: 'proxies',
    component: () => import('./pages/ProxiesPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.proxies', icon: 'globe', order: 40 } },
  },
]

export default routes
