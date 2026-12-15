import { IconDeviceMobile } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'phone',
    name: 'settings-phone',
    component: () => import('./pages/PhonePage.vue'),
    meta: {
      settings: {
        group: 'personal',
        label: '手机 App',
        order: 7,
        icon: IconDeviceMobile,
        description: '用手机 App 扫码连接这台服务器并登录，不用在手机上输入地址和密码。',
      },
    },
  },
]

export default routes
