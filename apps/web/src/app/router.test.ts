import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import type { RouteLocationNormalized } from 'vue-router'

import { useSession } from './auth/session'
import { guard, navItems, router } from './router'

describe('navItems', () => {
  it('lists workspace pages once, in order, including the empty-path home route', () => {
    expect(navItems(router.getRoutes())).toEqual([{ key: 'home', label: '概览' }])
  })
})

function to(name: string, fullPath = '/', meta: Record<string, unknown> = {}) {
  return { name, fullPath, meta, params: {}, query: {} } as unknown as RouteLocationNormalized
}

function sessionWith(state: Partial<ReturnType<typeof useSession>>) {
  const session = useSession()
  Object.assign(session, { loaded: true, setupRequired: false, user: null, workspaces: [] }, state)
  return session
}

describe('route guard', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('sends everyone to setup until the first admin exists', async () => {
    sessionWith({ setupRequired: true })
    expect(await guard(to('home', '/w/1'))).toEqual({ name: 'setup' })
    expect(await guard(to('setup', '/setup', { public: true }))).toBe(true)
  })

  it('asks anonymous users to log in and remembers where they were going', async () => {
    sessionWith({})
    expect(await guard(to('home', '/w/abc'))).toEqual({ name: 'login', query: { redirect: '/w/abc' } })
    expect(await guard(to('login', '/login', { public: true }))).toBe(true)
  })

  it('sends logged-in users from public pages to their first workspace', async () => {
    sessionWith({
      user: { id: 'u', email: 'a@b.c', display_name: 'A' },
      workspaces: [{ id: 'w1', name: 'W', role: 'owner' }],
    })
    expect(await guard(to('login', '/login', { public: true }))).toEqual({
      name: 'home',
      params: { workspaceId: 'w1' },
    })
    expect(await guard(to('home', '/w/w1'))).toBe(true)
  })
})
