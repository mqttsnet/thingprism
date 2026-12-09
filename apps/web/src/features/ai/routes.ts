import { IconCpu, IconSparkles } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'assistant',
    name: 'assistant',
    component: () => import('./pages/AssistantPage.vue'),
    meta: { nav: { section: 'content', label: 'AI 助手', order: 30, icon: IconSparkles, minRole: 'editor' } },
  },
  {
    path: 'models',
    name: 'settings-models',
    component: () => import('./pages/ModelSettingsPage.vue'),
    meta: {
      settings: {
        group: 'workspace',
        label: 'AI 模型',
        order: 10,
        icon: IconCpu,
        minRole: 'admin',
        description: '写作助手使用的模型服务。成员在对话里可以切换这里启用的模型。',
      },
    },
  },
]

export default routes
