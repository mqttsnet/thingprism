import { IconShieldLock, IconUsers } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

/** Installation-wide administration: listed only for super admins, whatever their workspace role. */
const routes: RouteRecordRaw[] = [
  {
    path: 'users',
    name: 'settings-users',
    component: () => import('./pages/UsersPage.vue'),
    meta: {
      settings: {
        group: 'system',
        label: '用户',
        order: 10,
        icon: IconUsers,
        superadmin: true,
        description: '这台 ThingPrism 上的所有用户：新建、停用、重置密码、设为超级管理员。',
      },
    },
  },
  {
    path: 'registration',
    name: 'settings-registration',
    component: () => import('./pages/SystemPage.vue'),
    meta: {
      settings: {
        group: 'system',
        label: '注册与登录',
        order: 20,
        icon: IconShieldLock,
        superadmin: true,
        description: '是否开放注册、允许哪些邮箱域名，以及 Google、GitHub 登录和发信服务的状态。',
      },
    },
  },
]

export default routes
