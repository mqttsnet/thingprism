import { IconBooks, IconPencilPlus } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'create',
    name: 'create',
    component: () => import('./pages/CreatePage.vue'),
    meta: { nav: '创作', navOrder: 10, navGroup: '内容', navIcon: IconPencilPlus },
  },
  {
    path: 'works',
    name: 'works',
    component: () => import('./pages/LibraryPage.vue'),
    meta: { nav: '作品库', navOrder: 11, navGroup: '内容', navIcon: IconBooks },
  },
  {
    path: 'works/:workId',
    name: 'work',
    component: () => import('./pages/WorkPage.vue'),
    meta: { navParent: 'works' },
  },
]

export default routes
