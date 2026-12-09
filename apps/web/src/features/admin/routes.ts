import { IconShieldLock, IconUsers } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

/** Installation-wide administration, listed only for super admins. */
const meta = { navGroup: '系统管理', navSuperadminOnly: true }

const routes: RouteRecordRaw[] = [
  {
    path: 'admin/users',
    name: 'admin-users',
    component: () => import('./pages/UsersPage.vue'),
    meta: { ...meta, nav: '用户', navOrder: 95, navIcon: IconUsers },
  },
  {
    path: 'admin/system',
    name: 'admin-system',
    component: () => import('./pages/SystemPage.vue'),
    meta: { ...meta, nav: '注册与登录', navOrder: 96, navIcon: IconShieldLock },
  },
]

export default routes
