import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'welcome',
    name: 'welcome',
    component: () => import('./WelcomePage.vue'),
    meta: { title: 'welcome.window' },
  },
]

export default routes
