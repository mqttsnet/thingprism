import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'works/:workId/edit',
    name: 'editor',
    component: () => import('./pages/EditorPage.vue'),
    meta: { navParent: 'works', title: '编辑' },
  },
]

export default routes
