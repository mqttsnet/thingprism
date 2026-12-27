import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import type { RouteLocationNormalized } from 'vue-router'

import { hasText } from '@/shared/i18n/text'
import { UI_ICONS } from '@/shared/icons/sprite'

import { useSession } from './auth/session'
import { atLeast, navPages, pageLabel, platformAtLeast, settingsGroups } from './navigation'
import { guard, router } from './router'
import { matches } from './search'

const keys = (groups: { key: string; pages: { key: string }[] }[]) => groups.map((g) => [g.key, g.pages.map((p) => p.key)])
const settingsOf = (role: string, platformRole?: string) => settingsGroups(router.getRoutes(), role, platformRole)

describe('navigation', () => {
  it('has every page of the rail once, in order, with a text and an icon', () => {
    const pages = navPages(router.getRoutes(), 'owner')
    const orders = pages.map((p) => p.order)
    expect(new Set(orders).size).toBe(orders.length)
    expect([...orders].sort((a, b) => a - b)).toEqual(orders)
    expect(pages.at(-1)?.key).toBe('settings')
    for (const page of pages) {
      expect(hasText(page.label), page.label).toBe(true)
      expect(UI_ICONS.has(page.icon), page.icon).toBe(true)
    }
  })

  it('has a text for every window title and settings page', () => {
    for (const route of router.getRoutes()) {
      const label = pageLabel(route)
      if (label) expect(hasText(label), `${String(route.name)}: ${label}`).toBe(true)
      const icon = route.meta.settings?.icon
      if (icon) expect(UI_ICONS.has(icon), icon).toBe(true)
    }
  })

  it('shows workspace administration to admins only', () => {
    const member = keys(settingsOf('member')).flatMap(([, pages]) => pages)
    expect(member).toContain('settings-general')
    expect(member).toContain('settings-team')
    expect(member).not.toContain('settings-admin')
    expect(keys(settingsOf('admin')).flatMap(([, pages]) => pages)).toContain('settings-admin')
  })

  it('adds platform administration for platform admins, whatever their workspace role', () => {
    const platform = (role: string) => keys(settingsOf('viewer', role)).find(([key]) => key === 'platform')?.[1] ?? []
    expect(platform('user')).toEqual([])
    expect(platform('admin')).toEqual(['settings-admin'])
    expect(platform('superadmin')).toEqual(['settings-admin'])
  })

  it('leads the old addresses of administration to its tabs', () => {
    const params = { workspaceId: 'w' }
    for (const [path, tab] of [['users', 'users'], ['signup-links', 'registration'], ['mail', 'mail'], ['security-log', 'security']]) {
      const record = router.getRoutes().find((r) => r.name === `settings-${path}`)
      expect(record?.path).toBe(`/w/:workspaceId/settings/${path}`)
      const redirect = record?.redirect as (to: object) => object
      expect(redirect({ params, query: { user: 'u' } })).toEqual({ name: 'settings-admin', params, query: { user: 'u', tab } })
    }
  })

  it('ranks roles', () => {
    expect(atLeast('admin', 'member')).toBe(true)
    expect(atLeast('viewer', 'member')).toBe(false)
    expect(atLeast('viewer', undefined)).toBe(true)
    expect(atLeast(undefined, 'viewer')).toBe(false)
    expect(platformAtLeast('superadmin', 'admin')).toBe(true)
    expect(platformAtLeast('user', 'admin')).toBe(false)
    expect(platformAtLeast(undefined, undefined)).toBe(true)
  })
})

describe('search', () => {
  it('finds a hit by every word, wherever it is', () => {
    const hit = { label: '工作', kind: 'OpenAI', words: ['Codex', 'shop-api'] }
    expect(matches('', hit)).toBe(true)
    expect(matches('openai SHOP', hit)).toBe(true)
    expect(matches('工作 claude', hit)).toBe(false)
  })
})

const user = { id: 'u', email: 'a@b.c', display_name: 'A', platform_role: 'user', mfa_enabled: false }
const workspace = (id: string, features: string[] = ['accounts', 'gateway']) => ({ id, name: id, role: 'owner', features, permissions: [] })

function to(name: string, path: string, meta: object = {}): RouteLocationNormalized {
  return { name, fullPath: path, path, meta, params: {}, query: {} } as unknown as RouteLocationNormalized
}

function sessionWith(state: object) {
  Object.assign(useSession(), { loaded: true, setupRequired: false, user: null, workspaces: [] }, state)
}

describe('route guard', () => {
  beforeEach(() => setActivePinia(createPinia()))
  const home = { name: 'home', params: { workspaceId: 'w1' } }

  it('sends everyone to setup until the first admin exists', async () => {
    sessionWith({ setupRequired: true })
    expect(await guard(to('home', '/w/1'))).toEqual({ name: 'setup' })
    expect(await guard(to('setup', '/setup', { public: true }))).toBe(true)
  })

  it('asks anonymous users to log in and remembers where they were going', async () => {
    sessionWith({})
    expect(await guard(to('home', '/w/abc'))).toEqual({ name: 'login', query: { redirect: '/w/abc' } })
    expect(await guard(to('login', '/login', { public: true }))).toBe(true)
    expect(await guard(to('register', '/register', { public: true }))).toBe(true)
  })

  it('sends logged-in users from public pages to their first workspace', async () => {
    sessionWith({ user, workspaces: [workspace('w1')] })
    expect(await guard(to('login', '/login', { public: true }))).toEqual(home)
    expect(await guard(to('home', '/w/w1'))).toBe(true)
  })

  it('finds the workspace for a page of the settings the desktop app opens', async () => {
    const link = { ...to('root', '/settings/devices'), fullPath: '/settings/devices?join=x' }
    sessionWith({ user, workspaces: [workspace('w1')] })
    expect(await guard(link)).toBe('/w/w1/settings/devices?join=x')
    expect(await guard({ ...to('root', '/welcome'), fullPath: '/welcome' })).toBe('/w/w1/welcome')
    sessionWith({})
    expect(await guard(link)).toEqual({ name: 'login', query: { redirect: '/settings/devices?join=x' } })
  })

  it('sends a link into a feature the workspace has not been given back to its first page', async () => {
    sessionWith({ user, workspaces: [workspace('w1', ['accounts'])] })
    const into = (feature: string) => ({ ...to('x', '/w/w1/x', { feature }), params: { workspaceId: 'w1' } })
    expect(await guard(into('gateway'))).toEqual(home)
    expect(await guard(into('accounts'))).toBe(true)
  })

  it('opens invitation links with or without a session', async () => {
    for (const state of [{}, { user, workspaces: [workspace('w1')] }]) {
      sessionWith(state)
      expect(await guard(to('invite', '/invite/t', { open: true }))).toBe(true)
    }
    expect(router.resolve('/invite/abc').name).toBe('invite')
  })
})
