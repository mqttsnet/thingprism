import type { RouteRecordRaw } from 'vue-router'

import { useAttentionCount } from './useAccountContext'

const routes: RouteRecordRaw[] = [
  {
    path: 'accounts',
    name: 'accounts',
    component: () => import('./pages/AccountsPage.vue'),
    meta: { nav: { place: 'main', label: 'nav.accounts', icon: 'users', order: 20, badge: useAttentionCount } },
  },
]

export default routes
