import type { RouteRecordRaw } from 'vue-router'

/** A backup opens everything of this installation, so only super admins see the page. */
const routes: RouteRecordRaw[] = [
  {
    path: 'backups',
    name: 'settings-backups',
    component: () => import('./pages/BackupsPage.vue'),
    meta: { settings: { group: 'app', label: 'backups.title', icon: 'box', order: 50, platformRole: 'superadmin' } },
  },
]

export default routes
