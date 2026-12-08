import { IconPhoto } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'media',
    name: 'media',
    component: () => import('./pages/MediaPage.vue'),
    meta: { nav: '素材', navOrder: 12, navGroup: '内容', navIcon: IconPhoto },
  },
]

export default routes
