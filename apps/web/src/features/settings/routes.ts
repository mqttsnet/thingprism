import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: 'general',
    name: 'settings-general',
    component: () => import('./pages/GeneralPage.vue'),
    meta: { settings: { group: 'app', label: 'settings.general', icon: 'sliders', order: 10 } },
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
    meta: { settings: { group: 'about', label: 'settings.about', icon: 'prism', order: 10 } },
  },
]

export default routes
