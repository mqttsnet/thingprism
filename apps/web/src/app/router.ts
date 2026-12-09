import { IconLayoutDashboard } from '@tabler/icons-vue'
import type { Component } from 'vue'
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
    /** Heading the entry is listed under. Defaults to `DEFAULT_NAV_GROUP`. */
    navGroup?: string
    /** Icon component shown before the label, e.g. one from @tabler/icons-vue. */
    navIcon?: Component
    /** Route name whose navigation entry stays highlighted on this (detail) page. */
    navParent?: string
    /** List the entry only for workspace owners and admins. */
    navAdminOnly?: boolean
    /** List the entry only for super admins (installation-wide administration). */
    navSuperadminOnly?: boolean
  }
}

export const DEFAULT_NAV_GROUP = '工作台'

export interface NavItem {
  key: string
  label: string
  group: string
  icon?: Component
  adminOnly?: boolean
  superadminOnly?: boolean
}

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('./auth/LoginPage.vue'), meta: { public: true } },
  { path: '/setup', name: 'setup', component: () => import('./auth/SetupPage.vue'), meta: { public: true } },
  { path: '/register', name: 'register', component: () => import('./auth/RegisterPage.vue'), meta: { public: true } },
  {
    path: '/w/:workspaceId',
    component: () => import('./AppShell.vue'),
    children: [
      { path: '', name: 'home', component: () => import('./HomePage.vue'), meta: { nav: '概览', navOrder: 0, navIcon: IconLayoutDashboard } },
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
export function navItems(records: RouteRecordNormalized[]): NavItem[] {
  return records
    .filter((r) => r.meta.nav && r.name)
    .sort((a, b) => (a.meta.navOrder ?? 99) - (b.meta.navOrder ?? 99))
    .map((r) => ({
      key: String(r.name),
      label: r.meta.nav!,
      group: r.meta.navGroup ?? DEFAULT_NAV_GROUP,
      icon: r.meta.navIcon,
      ...(r.meta.navAdminOnly ? { adminOnly: true } : {}),
      ...(r.meta.navSuperadminOnly ? { superadminOnly: true } : {}),
    }))
}

/** Navigation entries grouped by heading, groups in order of their first entry. */
export function navGroups(items: NavItem[]): { group: string; items: NavItem[] }[] {
  const groups = new Map<string, NavItem[]>()
  for (const item of items) groups.set(item.group, [...(groups.get(item.group) ?? []), item])
  return [...groups].map(([group, entries]) => ({ group, items: entries }))
}

export async function guard(to: RouteLocationNormalized) {
  const session = useSession()
  if (!session.loaded) await session.load()

  if (session.setupRequired) return to.name === 'setup' ? true : { name: 'setup' }
  if (!session.user) {
    if (to.name === 'login' || to.name === 'register') return true
    return { name: 'login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
  }
  if (to.meta.public || to.name === 'root') {
    const workspaceId = session.defaultWorkspaceId
    return workspaceId ? { name: 'home', params: { workspaceId } } : true
  }
  return true
}

router.beforeEach(guard)
