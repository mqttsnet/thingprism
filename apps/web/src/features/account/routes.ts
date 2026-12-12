import { IconKey, IconShieldCheck } from '@tabler/icons-vue'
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
  {
    path: 'security',
    name: 'settings-security',
    component: () => import('./pages/SecurityPage.vue'),
    meta: {
      settings: {
        group: 'personal',
        label: '账号安全',
        order: 6,
        icon: IconShieldCheck,
        description: '两步验证、登录着的设备，以及最近的登录记录。',
      },
    },
  },
]

export default routes
