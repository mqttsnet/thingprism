import { IconWorld } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'official-platforms',
    name: 'settings-official',
    component: () => import('./pages/OfficialPlatformsPage.vue'),
    meta: {
      settings: {
        group: 'workspace',
        label: '海外平台',
        order: 35,
        icon: IconWorld,
        minRole: 'admin',
        description: '通过官方接口发布到 Instagram、X、YouTube 等平台：在这里接入各平台的开发者应用。',
      },
    },
  },
]

export default routes
