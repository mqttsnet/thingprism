import type { RouteRecordRaw } from 'vue-router'

import { useUpdateNotice } from '@/app/updates/useUpdates'

const routes: RouteRecordRaw[] = [
  {
    path: 'general',
    name: 'settings-general',
    component: () => import('./pages/GeneralPage.vue'),
    meta: { settings: { group: 'app', label: 'settings.general', icon: 'sliders', order: 10 } },
  },
  {
    path: 'appearance',
    name: 'settings-appearance',
    component: () => import('./pages/AppearancePage.vue'),
    meta: { settings: { group: 'app', label: 'look.title', icon: 'palette', order: 15, ownHeading: true } },
  },
  {
    path: 'privacy',
    name: 'settings-privacy',
    component: () => import('./pages/PrivacyPage.vue'),
    meta: { settings: { group: 'app', label: 'settings.privacy', icon: 'eyeoff', order: 30 } },
  },
  {
    path: 'about',
    name: 'settings-about',
    component: () => import('./pages/AboutPage.vue'),
    meta: { settings: { group: 'about', label: 'settings.about', icon: 'prism', order: 10, notice: useUpdateNotice } },
  },
]

export default routes
