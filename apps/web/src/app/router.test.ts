import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import type { RouteLocationNormalized } from 'vue-router'

import { useSession } from './auth/session'
import { featureCommands, matches, searchProviders } from './commands'
import { attentionSources, dashboardPanels, dashboardStats, setupSteps } from './dashboard'
import { atLeast, navTree, settingsTree } from './navigation'
import { guard, router } from './router'

const keys = (tree: { key: string; pages: { key: string }[] }[]) =>
  tree.map((section) => [section.key, section.pages.map((p) => p.key)])

describe('navigation', () => {
  it('groups pages into sections in product order, including the empty-path home route', () => {
    expect(keys(navTree(router.getRoutes(), 'owner'))).toEqual([
      ['home', ['home']],
      ['agent', ['agent', 'agent-schedules']],
      ['content', ['works', 'variants', 'assistant']],
      ['library', ['media', 'sources']],
      ['publish', ['publish', 'publish-calendar']],
      ['accounts', ['accounts', 'runners', 'proxies']],
      ['insights', ['insights']],
    ])
  })

  it('shows each member only the pages their role allows', () => {
    expect(keys(navTree(router.getRoutes(), 'operator')).at(-2)).toEqual(['accounts', ['accounts', 'runners']])
    expect(keys(navTree(router.getRoutes(), 'viewer'))).toEqual([
      ['home', ['home']],
      ['content', ['works', 'variants']],
      ['library', ['media', 'sources']],
      ['publish', ['publish', 'publish-calendar']],
      ['accounts', ['accounts']],
      ['insights', ['insights']],
    ])
  })

  it('keeps detail pages out of the navigation', () => {
    const pages = navTree(router.getRoutes(), 'owner').flatMap((s) => s.pages.map((p) => p.key))
    expect(router.hasRoute('editor')).toBe(true)
    expect(pages).not.toContain('editor')
    expect(pages).not.toContain('work')
    expect(pages).not.toContain('variant-editor')
    expect(pages).not.toContain('agent-task')
  })

  it('lists settings pages by group; everyone sees the members, only admins change the workspace', () => {
    expect(keys(settingsTree(router.getRoutes(), 'admin'))).toEqual([
      ['personal', ['settings-appearance', 'settings-sign-in', 'settings-security', 'settings-notifications', 'settings-mcp']],
      [
        'workspace',
        [
          'settings-members',
          'settings-models',
          'settings-search',
          'settings-mail',
          'settings-official',
          'settings-announcements',
          'settings-audit',
        ],
      ],
      ['system', ['settings-about']],
    ])
    expect(keys(settingsTree(router.getRoutes(), 'editor'))).toEqual([
      ['personal', ['settings-appearance', 'settings-sign-in', 'settings-security', 'settings-notifications', 'settings-mcp']],
      ['workspace', ['settings-members']],
      ['system', ['settings-about']],
    ])
  })

  it('adds user and registration administration for super admins, whatever their workspace role', () => {
    expect(keys(settingsTree(router.getRoutes(), 'viewer', true)).at(-1)).toEqual([
      'system',
      ['settings-users', 'settings-registration', 'settings-security-log', 'settings-system-announcements', 'settings-about'],
    ])
  })

  it('ranks roles: operators can do what editors can', () => {
    expect(atLeast('operator', 'editor')).toBe(true)
    expect(atLeast('editor', 'operator')).toBe(false)
    expect(atLeast('viewer', undefined)).toBe(true)
    expect(atLeast(undefined, 'viewer')).toBe(false)
  })
})

describe('commands and the home page', () => {
  it('offers the 新建 actions in order, each with a target', () => {
    const create = featureCommands.filter((c) => c.group === 'create')
    expect(create.map((c) => c.id)).toEqual([
      'new-work',
      'upload-assets',
      'new-link-source',
      'new-note-source',
      'new-conversation',
      'new-agent-task',
      'new-account',
    ])
    for (const command of featureCommands) expect(Boolean(command.to) !== Boolean(command.run)).toBe(true)
  })

  it('searches works, platform versions, assets, publishes, sources and accounts', () => {
    expect(searchProviders.map((p) => p.id)).toEqual(['works', 'variants', 'assets', 'publish', 'sources', 'accounts'])
  })

  it('matches every word of the query', () => {
    expect(matches('新建 作品', '新建作品')).toBe(true)
    expect(matches('upload', '上传素材', undefined, 'upload', 'image')).toBe(true)
    expect(matches('作品 视频', '新建作品')).toBe(false)
  })

  it('collects 需要处理, stats, setup steps and panels from features', () => {
    expect(attentionSources.map((s) => s.id)).toEqual(['publishing', 'agent', 'accounts', 'variants'])
    expect(dashboardStats.map((s) => s.id)).toEqual(['works', 'variants', 'assets', 'sources', 'accounts', 'published-week'])
    expect(setupSteps.map((s) => s.id)).toEqual(['ai-model', 'first-work', 'first-asset', 'first-source', 'first-account'])
    expect(dashboardPanels.map((p) => p.id)).toEqual(['announcements', 'publish-upcoming', 'recent-works', 'variants-attention', 'assistant'])
    // Every step's command exists.
    for (const step of setupSteps) {
      if (step.action.command) expect(featureCommands.some((c) => c.id === step.action.command)).toBe(true)
    }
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
    expect(await guard(to('register', '/register', { public: true }))).toBe(true)
  })

  it('sends logged-in users from public pages to their first workspace', async () => {
    sessionWith({
      user: { id: 'u', email: 'a@b.c', display_name: 'A', is_superadmin: false, mfa_enabled: false },
      workspaces: [{ id: 'w1', name: 'W', role: 'owner' }],
    })
    expect(await guard(to('login', '/login', { public: true }))).toEqual({
      name: 'home',
      params: { workspaceId: 'w1' },
    })
    expect(await guard(to('register', '/register', { public: true }))).toEqual({
      name: 'home',
      params: { workspaceId: 'w1' },
    })
    expect(await guard(to('home', '/w/w1'))).toBe(true)
  })

  it('opens invitation links with or without a session', async () => {
    sessionWith({})
    expect(await guard(to('invite', '/invite/t', { open: true }))).toBe(true)
    sessionWith({ user: { id: 'u', email: 'a@b.c', display_name: 'A', is_superadmin: false, mfa_enabled: false }, workspaces: [{ id: 'w1', name: 'W', role: 'owner' }] })
    expect(await guard(to('invite', '/invite/t', { open: true }))).toBe(true)
    expect(router.resolve('/invite/abc').name).toBe('invite')
  })
})
