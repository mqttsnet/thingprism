import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'overview',
    name: 'overview',
    component: () => import('./pages/OverviewPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.overview', icon: 'prism', order: 10 } },
  },
]

export default routes
