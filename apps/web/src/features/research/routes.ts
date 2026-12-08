import { IconBookmarks } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'sources',
    name: 'sources',
    component: () => import('./pages/SourcesPage.vue'),
    meta: { nav: '资料', navOrder: 14, navGroup: '内容', navIcon: IconBookmarks },
  },
]

export default routes
