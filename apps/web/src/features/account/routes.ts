import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'sign-in',
    name: 'settings-sign-in',
    component: () => import('./pages/AccountPage.vue'),
    meta: { settings: { group: 'me', label: 'account.signIn', icon: 'key', order: 10 } },
  },
  {
    path: 'security',
    name: 'settings-security',
    component: () => import('./pages/SecurityPage.vue'),
    meta: { settings: { group: 'me', label: 'account.security', icon: 'lock', order: 20 } },
  },
]

export default routes
