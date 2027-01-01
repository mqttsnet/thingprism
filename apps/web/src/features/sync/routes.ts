import type { RouteRecordRaw } from 'vue-router'

/** 同步: one entry. On a computer it is about that computer, on a server about what it keeps for you. */
const routes: RouteRecordRaw[] = [
  {
    path: 'sync',
    name: 'settings-sync',
    component: () => import('./pages/SyncPage.vue'),
    meta: { settings: { group: 'app', label: 'sync.title', icon: 'cloud', order: 40 } },
  },
]

export default routes
