import { IconSparkles } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'assistant',
    name: 'assistant',
    component: () => import('./pages/AssistantPage.vue'),
    meta: { nav: 'AI 助手', navOrder: 13, navGroup: '内容', navIcon: IconSparkles },
  },
]

export default routes
