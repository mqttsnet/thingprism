import { IconHistory } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'audit',
    name: 'settings-audit',
    component: () => import('./pages/AuditPage.vue'),
    meta: {
      settings: {
        group: 'workspace',
        label: '操作记录',
        order: 50,
        icon: IconHistory,
        minRole: 'admin',
        description: '谁在什么时候做了什么：成员、账号、代理、执行节点和发布。',
      },
    },
  },
]

export default routes
