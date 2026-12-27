import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'usage',
    name: 'usage',
    component: () => import('./pages/UsagePage.vue'),
    meta: { nav: { place: 'main', label: 'nav.usage', icon: 'chart', order: 70 } },
  },
]

export default routes
