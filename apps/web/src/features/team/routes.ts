import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'team',
    name: 'settings-team',
    component: () => import('./pages/TeamPage.vue'),
    meta: { settings: { group: 'pages', label: 'nav.team', icon: 'team', order: 20, ownHeading: true } },
  },
  {
    path: '/invite/:token',
    name: 'invite',
    component: () => import('./pages/InvitePage.vue'),
    meta: { open: true, title: 'team.join.title' },
  },
]

export default routes
