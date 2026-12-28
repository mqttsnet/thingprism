import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'toolkit',
    name: 'toolkit',
    component: () => import('./pages/ToolkitPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.toolkit', icon: 'star', order: 90 } },
  },
]

export default routes
