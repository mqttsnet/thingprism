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
    meta: { settings: { group: 'platform', label: 'admin.users', icon: 'users', order: 10, platformRole: 'admin' } },
  },
  {
    path: 'workspaces',
    name: 'settings-workspaces',
    component: () => import('./pages/WorkspacesPage.vue'),
    meta: { settings: { group: 'platform', label: 'admin.workspaces', icon: 'box', order: 20, platformRole: 'admin' } },
  },
  {
    path: 'signup-links',
    name: 'settings-signup-links',
    component: () => import('./pages/SignupLinksPage.vue'),
    meta: { settings: { group: 'platform', label: 'admin.links', icon: 'copy', order: 30, platformRole: 'admin' } },
  },
  {
    path: 'registration',
    name: 'settings-registration',
    component: () => import('./pages/SystemPage.vue'),
    meta: { settings: { group: 'platform', label: 'admin.registration', icon: 'lock', order: 40, platformRole: 'admin' } },
  },
  {
    path: 'security-log',
    name: 'settings-security-log',
    component: () => import('./pages/SecurityLogPage.vue'),
    meta: { settings: { group: 'platform', label: 'admin.securityLog', icon: 'clock', order: 50, platformRole: 'superadmin' } },
  },
]

export default routes
