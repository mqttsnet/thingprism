import { watchEffect } from 'vue'
import {
  createRouter,
  createWebHistory,
  type RouteLocationNormalized,
  type RouteRecordRaw,
} from 'vue-router'

import { t } from '@/shared/i18n/text'

import { useSession } from './auth/session'
import { takeSetupToken } from './auth/setupToken'
import { featureRoutes, openRoutes, settingsRoutes } from './features'
import { navPages, pageLabel, settingsGroups, type NavEntry, type SettingsEntry } from './navigation'
import { useUpdateNotice } from './updates/useUpdates'
import { enabled, type Feature } from './workspaceFeatures'

declare module 'vue-router' {
  interface RouteMeta {
    /** Reachable without a session (login, setup); signed-in members are sent to their workspace. */
    public?: boolean
    /** Reachable with or without a session, outside any workspace (an invitation link). */
    open?: boolean
    /** Place in the rail; pages without it are reached from other pages. */
    nav?: NavEntry
    /** Place in the settings (the route is then mounted under settings/). */
    settings?: SettingsEntry
    /** Name of the route whose entry stays highlighted on this page. */
    navParent?: string
    /** Window title when it is not the navigation label; a message key. */
    title?: string
    /** Workspace feature the page belongs to, stamped from its folder (see ./features.ts). */
    feature?: Feature
  }
}

export const APP_NAME = 'ThingPrism'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('./auth/LoginPage.vue'), meta: { public: true, title: 'nav.login' } },
  { path: '/setup', name: 'setup', component: () => import('./auth/SetupPage.vue'), meta: { public: true, title: 'nav.setup' } },
  { path: '/register', name: 'register', component: () => import('./auth/RegisterPage.vue'), meta: { public: true, title: 'nav.register' } },
  { path: '/new-password', name: 'new-password', component: () => import('./auth/NewPasswordPage.vue'), meta: { open: true, title: 'nav.newPassword' } },
  ...openRoutes,
  {
    path: '/w/:workspaceId',
    component: () => import('./AppShell.vue'),
    children: [
      { path: '', name: 'home', component: { render: () => null }, beforeEnter: firstPage },
      ...featureRoutes,
      {
        // The phone's 更多 tab: every page without a tab of its own, and the settings.
        path: 'more',
        name: 'more',
        component: () => import('./phone/MorePage.vue'),
        meta: { title: 'nav.more' },
      },
      {
        path: 'settings',
        name: 'settings',
        component: () => import('./SettingsLayout.vue'),
        meta: { nav: { place: 'lower', label: 'nav.settings', icon: 'sliders', order: 200, notice: useUpdateNotice } },
        redirect: firstSettingsPage,
        children: settingsRoutes,
      },
    ],
  },
  { path: '/:pathMatch(.*)*', name: 'root', component: { render: () => null } },
]

takeSetupToken()
export const router = createRouter({
  history: createWebHistory(),
  routes,
  // Phones scroll the document (desktop scrolls inside the panel): back returns to where you were, a
  // new page starts at the top.
  scrollBehavior: (to, from, saved) => saved ?? (to.path !== from.path ? { top: 0 } : undefined),
})

type WithParams = Pick<RouteLocationNormalized, 'params'>

function workspaceOf(to: WithParams) {
  return useSession().workspaces.find((w) => w.id === to.params.workspaceId)
}

/** A workspace opens on the first page of its rail: the overview, unless it has not been given that. */
function firstPage(to: WithParams) {
  const workspace = workspaceOf(to)
  const first = navPages(router.getRoutes(), workspace?.role ?? 'viewer', workspace?.features)[0]
  return { name: first?.key ?? 'settings', params: to.params }
}

/** /settings opens the first settings page the member may see. */
function firstSettingsPage(to: WithParams) {
  const workspace = workspaceOf(to)
  const platformRole = useSession().user?.platform_role
  const first = settingsGroups(router.getRoutes(), workspace?.role, platformRole, workspace?.features)[0]?.pages[0]
  return { name: first!.key, params: to.params }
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
    // The desktop app knows a page of the settings and the welcome, not in which workspace somebody is.
    if (workspaceId && to.name === 'root' && (to.path.startsWith('/settings/') || to.path === '/welcome')) return `/w/${workspaceId}${to.fullPath}`
    return workspaceId ? { name: 'home', params: { workspaceId } } : true
  }
  if (to.meta.feature) {
    // A bookmark or link into a feature this workspace has not been given: back to its first page.
    const workspace = workspaceOf(to)
    if (workspace && !enabled(to.meta.feature, workspace.features)) return { name: 'home', params: { workspaceId: workspace.id } }
  }
  return true
}

router.beforeEach(guard)
watchEffect(() => {
  const label = pageLabel(router.currentRoute.value)
  document.title = label ? `${t(label)} · ${APP_NAME}` : APP_NAME
})
