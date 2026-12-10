import { IconKey } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'sign-in',
    name: 'settings-sign-in',
    component: () => import('./pages/AccountPage.vue'),
    meta: {
      settings: {
        group: 'personal',
        label: '登录方式',
        order: 5,
        icon: IconKey,
        description: '除了邮箱和密码，还可以绑定 Google 或 GitHub 账号来登录。',
      },
    },
  },
]

export default routes
