import type { RouteRecordRaw, RouteRecordRedirectOption } from 'vue-router'

/**
 * Administration, one entry of the settings with a tab for each part. The addresses the parts
 * had as pages of their own lead to their tab.
 */
const MOVED = {
  users: 'users',
  workspaces: 'workspaces',
  'signup-links': 'registration',
  registration: 'registration',
  mail: 'mail',
  announcements: 'announcements',
  'system-announcements': 'announcements',
  'security-log': 'security',
}

const toTab =
  (tab: string): RouteRecordRedirectOption =>
  (to) => ({ name: 'settings-admin', params: to.params, query: { ...to.query, tab } })

const routes: RouteRecordRaw[] = [
  {
    path: 'admin',
    name: 'settings-admin',
    component: () => import('./pages/AdminPage.vue'),
    meta: { settings: { group: 'platform', label: 'nav.administration', icon: 'server', order: 10, minRole: 'admin', platformRole: 'admin', ownHeading: true } },
  },
  ...Object.entries(MOVED).map(([path, tab]) => ({ path: `settings/${path}`, name: `settings-${path}`, redirect: toTab(tab) })),
]

export default routes
