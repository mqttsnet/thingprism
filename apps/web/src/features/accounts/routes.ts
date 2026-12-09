import { IconServer2, IconUserCircle, IconWorld } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'accounts',
    name: 'accounts',
    component: () => import('./pages/AccountsPage.vue'),
    meta: { nav: { section: 'accounts', label: '平台账号', order: 10, icon: IconUserCircle } },
  },
  {
    path: 'runners',
    name: 'runners',
    component: () => import('./pages/RunnersPage.vue'),
    meta: { nav: { section: 'accounts', label: '执行节点', order: 20, icon: IconServer2, minRole: 'operator' } },
  },
  {
    path: 'proxies',
    name: 'proxies',
    component: () => import('./pages/ProxiesPage.vue'),
    meta: { nav: { section: 'accounts', label: '代理', order: 30, icon: IconWorld, minRole: 'admin' } },
  },
]

export default routes
