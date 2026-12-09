import { IconDevices } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'variants',
    name: 'variants',
    component: () => import('./pages/VariantsPage.vue'),
    meta: { nav: { section: 'content', label: '平台稿', order: 20, icon: IconDevices } },
  },
  {
    path: 'works/:workId/variants/:documentId',
    name: 'variant-editor',
    component: () => import('./pages/VariantEditorPage.vue'),
    meta: { navParent: 'variants', title: '平台稿' },
  },
]

export default routes
