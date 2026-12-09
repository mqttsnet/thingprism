import { IconChartHistogram } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'insights',
    name: 'insights',
    component: () => import('./pages/InsightsPage.vue'),
    meta: { nav: { section: 'insights', label: '复盘', order: 10, icon: IconChartHistogram } },
  },
]

export default routes
