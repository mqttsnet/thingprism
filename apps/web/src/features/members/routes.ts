import { IconUsers } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'members',
    name: 'settings-members',
    component: () => import('./pages/MembersPage.vue'),
    meta: {
      settings: {
        group: 'workspace',
        label: '成员',
        order: 0,
        icon: IconUsers,
        description: '工作区里的人和他们的角色。管理员可以用邀请链接请人加入。',
      },
    },
  },
  {
    path: '/invite/:token',
    name: 'invite',
    component: () => import('./pages/InvitePage.vue'),
    meta: { open: true, title: '加入工作区' },
  },
]

export default routes
