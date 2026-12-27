import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'work',
    name: 'instances',
    component: () => import('./pages/WorkPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.work', icon: 'run', order: 50 } },
  },
]

export default routes
