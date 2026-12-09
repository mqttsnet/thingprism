import { IconBooks } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'works',
    name: 'works',
    component: () => import('./pages/LibraryPage.vue'),
    meta: { nav: { section: 'content', label: '作品', order: 10, icon: IconBooks } },
  },
  // 「创作」 was merged into 作品 (new works start from the 新建 menu); keep old links working.
  { path: 'create', name: 'create', redirect: (to) => ({ name: 'works', params: to.params }) },
  {
    path: 'works/:workId',
    name: 'work',
    component: () => import('./pages/WorkPage.vue'),
    meta: { navParent: 'works', title: '作品详情' },
  },
]

export default routes
