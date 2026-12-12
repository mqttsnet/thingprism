import { IconInfoCircle, IconLayoutDashboard, IconPalette } from '@tabler/icons-vue'
import {
  createRouter,
  createWebHistory,
  type RouteLocationNormalized,
  type RouteRecordRaw,
} from 'vue-router'

import { useSession } from './auth/session'
import { featureRoutes, openRoutes, settingsRoutes } from './features'
import { pageLabel, settingsTree, type NavEntry, type SettingsEntry } from './navigation'
import { enabled, type Feature } from './workspaceFeatures'

declare module 'vue-router' {
  interface RouteMeta {
    /** Reachable without a session (login, setup); signed-in members are sent to their workspace. */
    public?: boolean
    /** Reachable with or without a session, outside any workspace (an invitation link). */
    open?: boolean
    /** Place in the side navigation; pages without it are reached from other pages. */
    nav?: NavEntry
    /** Place in the settings navigation (the route is then mounted under settings/). */
    settings?: SettingsEntry
    /** Route name whose navigation entry stays highlighted on this (detail) page. */
    navParent?: string
    /** Window title when it is not the navigation label. */
    title?: string
    /** On a phone the page fills the screen, without the tab bar (an editor). */
    immersive?: boolean
    /** Workspace feature the page belongs to, stamped from its folder (see ./features.ts). */
    feature?: Feature
  }
}

export const APP_NAME = 'ThingPrism'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('./auth/LoginPage.vue'), meta: { public: true, title: '登录' } },
  { path: '/setup', name: 'setup', component: () => import('./auth/SetupPage.vue'), meta: { public: true, title: '初始化' } },
  { path: '/register', name: 'register', component: () => import('./auth/RegisterPage.vue'), meta: { public: true, title: '注册' } },
  ...openRoutes,
  {
    path: '/w/:workspaceId',
    component: () => import('./AppShell.vue'),
    children: [
      {
        path: '',
        name: 'home',
        component: () => import('./HomePage.vue'),
        meta: { nav: { section: 'home', label: '工作台', order: 0, icon: IconLayoutDashboard } },
      },
      ...featureRoutes,
      {
        // The phone's 我的 tab: everything without a tab of its own, settings and sign out.
        path: 'me',
        name: 'me',
        component: () => import('./phone/MePage.vue'),
        meta: { title: '我的' },
      },
      {
        path: 'settings',
        component: () => import('./settings/SettingsLayout.vue'),
        children: [
          { path: '', name: 'settings', component: { render: () => null }, beforeEnter: firstSettingsPage },
          {
            path: 'appearance',
            name: 'settings-appearance',
            component: () => import('./settings/AppearancePage.vue'),
            meta: {
              settings: { group: 'personal', label: '外观与账户', order: 0, icon: IconPalette, description: '界面配色、侧边栏和你的登录信息。' },
            },
          },
          {
            path: 'about',
            name: 'settings-about',
            component: () => import('./settings/AboutPage.vue'),
            meta: {
              settings: { group: 'system', label: '关于与诊断', order: 90, icon: IconInfoCircle, description: '版本与更新、开源仓库和社区、运行状态和诊断包。' },
            },
          },
          ...settingsRoutes,
        ],
      },
    ],
  },
  { path: '/:pathMatch(.*)*', name: 'root', component: { render: () => null } },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
  // Phones scroll the document (desktop scrolls inside the layout): back returns to where you were,
  // a new page starts at the top.
  scrollBehavior: (to, from, saved) => saved ?? (to.path !== from.path ? { top: 0 } : undefined),
})

/** /settings opens the first settings page the member may see. */
function firstSettingsPage(to: RouteLocationNormalized) {
  const session = useSession()
  const workspace = session.workspaces.find((w) => w.id === to.params.workspaceId)
  const first = settingsTree(router.getRoutes(), workspace?.role, session.user?.platform_role, workspace?.features)[0]?.pages[0]
  return first ? { name: first.key, params: to.params } : { name: 'home', params: to.params }
}

export async function guard(to: RouteLocationNormalized) {
  const session = useSession()
  if (!session.loaded) await session.load()

  if (session.setupRequired) return to.name === 'setup' ? true : { name: 'setup' }
  if (to.meta.open) return true
  if (!session.user) {
    if (to.name === 'login' || to.name === 'register') return true
    return { name: 'login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
  }
  if (to.meta.public || to.name === 'root') {
    const workspaceId = session.defaultWorkspaceId
    return workspaceId ? { name: 'home', params: { workspaceId } } : true
  }
  if (to.meta.feature) {
    // A bookmark or link into a feature this workspace has not been given: back to its home page.
    const workspace = session.workspaces.find((w) => w.id === to.params.workspaceId)
    if (workspace && !enabled(to.meta.feature, workspace.features)) return { name: 'home', params: { workspaceId: workspace.id } }
  }
  return true
}

router.beforeEach(guard)
router.afterEach((to) => {
  const label = pageLabel(to)
  document.title = label ? `${label} · ${APP_NAME}` : APP_NAME
})
