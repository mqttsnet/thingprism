import type { RouteRecordRaw } from 'vue-router'

import { IN_APP, PHONE_QUERY } from '@/app/phone/platform'

/** A board floats beside other work: a phone has no such place. */
const hasRoom = () => !IN_APP && !globalThis.matchMedia?.(PHONE_QUERY).matches

const routes: RouteRecordRaw[] = [
  {
    path: 'board',
    name: 'settings-board',
    component: () => import('./pages/BoardPage.vue'),
    beforeEnter: (to) => hasRoom() || { name: 'settings', params: to.params },
    meta: { settings: { group: 'app', label: 'board.title', icon: 'cards', order: 25, ownHeading: true, when: hasRoom } },
  },
]

export default routes
