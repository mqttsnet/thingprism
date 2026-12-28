import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'chat',
    name: 'chat',
    component: () => import('./pages/ChatPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.chat', icon: 'chat', order: 60 } },
  },
]

export default routes
