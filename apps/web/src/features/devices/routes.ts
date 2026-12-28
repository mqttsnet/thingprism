import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    // The link of 连接电脑, opened in a browser.
    path: '/connect',
    name: 'connect-computer',
    component: () => import('./pages/ConnectPage.vue'),
    meta: { open: true, title: 'devices.connect.title' },
  },
  {
    path: 'devices',
    name: 'settings-devices',
    component: () => import('./pages/DevicesPage.vue'),
    meta: { settings: { group: 'pages', label: 'nav.devices', icon: 'pc', order: 10, ownHeading: true } },
  },
]

export default routes
