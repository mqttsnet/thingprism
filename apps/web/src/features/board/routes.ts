import type { RouteRecordRaw } from 'vue-router'

import { IN_APP } from '@/app/phone/platform'
import { inDesktopApp } from '@/shared/native/desktop'

/** A board floats beside other work: on a phone there is no such place. */
const hasRoom = () => inDesktopApp() || (!IN_APP && !globalThis.matchMedia?.('(pointer: coarse)').matches)

const routes: RouteRecordRaw[] = [
  {
    path: 'board',
    name: 'settings-board',
    component: () => import('./pages/BoardPage.vue'),
    meta: { settings: { group: 'app', label: 'board.title', icon: 'cards', order: 25, ownHeading: true, when: hasRoom } },
  },
]

export default routes
