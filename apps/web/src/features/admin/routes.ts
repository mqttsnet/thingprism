import { IconBuildingCommunity, IconHistory, IconLink, IconShieldLock, IconUsers } from '@tabler/icons-vue'
import type { RouteRecordRaw } from 'vue-router'

/**
 * Platform administration: listed for platform admins and super admins, whatever their workspace
 * role. It manages accounts, sign-up and what each workspace may use, never a workspace's content.
 */
const routes: RouteRecordRaw[] = [
  {
    path: 'users',
    name: 'settings-users',
    component: () => import('./pages/UsersPage.vue'),
    meta: {
      settings: {
        group: 'platform',
        label: '用户',
        order: 10,
        icon: IconUsers,
        platformRole: 'admin',
        description: '这个平台上的所有用户：审核注册、停用、重置密码、分配平台角色和工作区。',
      },
    },
  },
  {
    path: 'workspaces',
    name: 'settings-workspaces',
    component: () => import('./pages/WorkspacesPage.vue'),
    meta: {
      settings: {
        group: 'platform',
        label: '工作区与功能',
        order: 20,
        icon: IconBuildingCommunity,
        platformRole: 'admin',
        description: '数据按工作区划分。在这里决定每个工作区开通哪些功能、最多多少成员和平台账号。',
      },
    },
  },
  {
    path: 'signup-links',
    name: 'settings-signup-links',
    component: () => import('./pages/SignupLinksPage.vue'),
    meta: {
      settings: {
        group: 'platform',
        label: '注册链接',
        order: 30,
        icon: IconLink,
        platformRole: 'admin',
        description: '发给新用户的注册链接和注册码，可以限制人数和有效期，随时作废。',
      },
    },
  },
  {
    path: 'registration',
    name: 'settings-registration',
    component: () => import('./pages/SystemPage.vue'),
    meta: {
      settings: {
        group: 'platform',
        label: '注册与登录',
        order: 40,
        icon: IconShieldLock,
        platformRole: 'admin',
        description: '注册方式（不开放、凭链接、开放并审核）、邮箱验证、域名限制，以及第三方登录和发信服务的状态。',
      },
    },
  },
  {
    path: 'security-log',
    name: 'settings-security-log',
    component: () => import('./pages/SecurityLogPage.vue'),
    meta: {
      settings: {
        group: 'platform',
        label: '安全日志',
        order: 50,
        icon: IconHistory,
        platformRole: 'superadmin',
        description: '所有用户的登录、失败的尝试、两步验证和平台管理操作，可以按类别、用户和 IP 筛选。',
      },
    },
  },
]

export default routes
