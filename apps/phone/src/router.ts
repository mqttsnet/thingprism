import { createRouter, createWebHistory } from '@ionic/vue-router'
import type { RouteLocationNormalized, RouteRecordRaw } from 'vue-router'

import { useSession } from '@/app/auth/session'

import TabsPage from './pages/TabsPage.vue'
import { useCurrentWorkspace } from './workspace'

declare module 'vue-router' {
  interface RouteMeta {
    /** Reachable without a session (sign-in, pairing). */
    public?: boolean
  }
}

/**
 * Pages of the phone app, below /m/. Each tab keeps its own navigation stack, so a page belongs to
 * the tab whose path it starts with (Ionic matches the tab buttons' href). Links from
 * notifications and the web app (see @/app/phoneApp `phonePath`) arrive at the short paths
 * redirected below; `?w=` picks the workspace.
 */
export const routes: RouteRecordRaw[] = [
  { path: '/login', component: () => import('./pages/LoginPage.vue'), meta: { public: true } },
  { path: '/pair', component: () => import('./pages/PairPage.vue'), meta: { public: true } },
  {
    path: '/',
    component: TabsPage,
    children: [
      { path: '', redirect: (to) => ({ path: '/home', query: to.query }) },
      { path: 'home', component: () => import('./pages/HomePage.vue') },
      { path: 'home/notifications', component: () => import('./pages/InboxPage.vue') },
      { path: 'home/agent', component: () => import('./pages/AgentPage.vue') },
      { path: 'home/agent/:taskId', component: () => import('./pages/TaskPage.vue') },
      { path: 'home/insights', component: () => import('./pages/InsightsPage.vue') },
      { path: 'works', component: () => import('./pages/WorksPage.vue') },
      { path: 'works/:workId', component: () => import('./pages/WorkPage.vue') },
      { path: 'works/:workId/edit', component: () => import('./pages/EditPage.vue') },
      { path: 'jobs', component: () => import('./pages/JobsPage.vue') },
      { path: 'jobs/:jobId', component: () => import('./pages/JobPage.vue') },
      { path: 'jobs/:jobId/browser/:sessionId', component: () => import('./pages/BrowserPage.vue') },
      { path: 'accounts', component: () => import('./pages/AccountsPage.vue') },
      { path: 'accounts/:accountId', component: () => import('./pages/AccountPage.vue') },
      { path: 'accounts/:accountId/browser/:sessionId', component: () => import('./pages/BrowserPage.vue') },
      { path: 'me', component: () => import('./pages/MePage.vue') },
      { path: 'me/profile', component: () => import('./pages/ProfilePage.vue') },
      { path: 'me/security', component: () => import('./pages/SecurityPage.vue') },
      { path: 'me/devices', component: () => import('./pages/DevicesPage.vue') },
      { path: 'me/phone', component: () => import('./pages/PhoneInfoPage.vue') },
      { path: 'me/notifications', component: () => import('./pages/NotifySettingsPage.vue') },
    ],
  },
  { path: '/notifications', redirect: (to) => ({ path: '/home/notifications', query: to.query }) },
  { path: '/agent', redirect: (to) => ({ path: '/home/agent', query: to.query }) },
  { path: '/agent/:taskId', redirect: (to) => ({ path: `/home/agent/${String(to.params.taskId)}`, query: to.query }) },
  { path: '/insights', redirect: (to) => ({ path: '/home/insights', query: to.query }) },
  { path: '/:pathMatch(.*)*', redirect: '/home' },
]

export const router = createRouter({ history: createWebHistory('/m/'), routes })

export async function guard(to: RouteLocationNormalized) {
  const session = useSession()
  if (!session.loaded) {
    try {
      await session.load()
    } catch {
      // The server cannot be reached: the sign-in page says so and offers to try again.
      return to.meta.public ? true : { path: '/login', query: { redirect: to.fullPath } }
    }
  }
  if (to.meta.public) {
    return to.path === '/login' && session.user ? { path: '/home' } : true
  }
  if (!session.user) return { path: '/login', query: to.fullPath === '/home' ? {} : { redirect: to.fullPath } }
  const wanted = typeof to.query.w === 'string' ? to.query.w : null
  if (wanted && session.workspaces.some((w) => w.id === wanted)) useCurrentWorkspace().choose(wanted)
  return true
}

router.beforeEach(guard)
