import { IconPhoto } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'media',
    name: 'media',
    component: () => import('./pages/MediaPage.vue'),
    meta: { nav: { section: 'library', label: '素材', order: 10, icon: IconPhoto } },
  },
]

export default routes
