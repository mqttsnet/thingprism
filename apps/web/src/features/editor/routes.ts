import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'works/:workId/edit',
    name: 'editor',
    component: () => import('./pages/EditorPage.vue'),
    meta: { navParent: 'works' },
  },
]

export default routes
