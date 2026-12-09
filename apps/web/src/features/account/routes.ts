import type { RouteRecordRaw } from 'vue-router'

/** Reached from the account menu in the header, not the side navigation. */
const routes: RouteRecordRaw[] = [
  { path: 'account', name: 'account', component: () => import('./pages/AccountPage.vue') },
]

export default routes
