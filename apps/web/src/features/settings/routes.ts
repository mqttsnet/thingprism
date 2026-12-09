import { IconSettings } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'settings',
    name: 'settings',
    component: () => import('./pages/SettingsPage.vue'),
    meta: { nav: '设置', navOrder: 90, navGroup: '管理', navIcon: IconSettings, navAdminOnly: true },
  },
]

export default routes
