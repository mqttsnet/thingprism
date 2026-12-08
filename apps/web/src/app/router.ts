import {
  createRouter,
  createWebHistory,
  type RouteLocationNormalized,
  type RouteRecordNormalized,
  type RouteRecordRaw,
} from 'vue-router'

import { useSession } from './auth/session'
import { featureRoutes } from './features'

declare module 'vue-router' {
  interface RouteMeta {
    /** Reachable without a session (login, setup). */
    public?: boolean
    /** Label in the side navigation; routes without it are not listed. */
    nav?: string
    navOrder?: number
  }
}

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('./auth/LoginPage.vue'), meta: { public: true } },
  { path: '/setup', name: 'setup', component: () => import('./auth/SetupPage.vue'), meta: { public: true } },
  {
    path: '/w/:workspaceId',
    component: () => import('./AppShell.vue'),
    children: [
      { path: '', name: 'home', component: () => import('./HomePage.vue'), meta: { nav: '概览', navOrder: 0 } },
      ...featureRoutes,
    ],
  },
  { path: '/:pathMatch(.*)*', name: 'root', component: { render: () => null } },
]

export const router = createRouter({ history: createWebHistory(), routes })

/**
 * Side navigation entries. Only routes under /w/:workspaceId carry `meta.nav`. Read them from the
 * flattened route list: an empty-path child normalizes to its parent's path, so walking a
 * parent's `children` by path is unreliable.
 */
export function navItems(records: RouteRecordNormalized[]): { key: string; label: string }[] {
  return records
    .filter((r) => r.meta.nav && r.name)
    .sort((a, b) => (a.meta.navOrder ?? 99) - (b.meta.navOrder ?? 99))
    .map((r) => ({ key: String(r.name), label: r.meta.nav! }))
}

export async function guard(to: RouteLocationNormalized) {
  const session = useSession()
  if (!session.loaded) await session.load()

  if (session.setupRequired) return to.name === 'setup' ? true : { name: 'setup' }
  if (!session.user) {
    return to.name === 'login' ? true : { name: 'login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
  }
  if (to.meta.public || to.name === 'root') {
    const workspaceId = session.defaultWorkspaceId
    return workspaceId ? { name: 'home', params: { workspaceId } } : true
  }
  return true
}

router.beforeEach(guard)
