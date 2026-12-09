import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import type { RouteLocationNormalized } from 'vue-router'

import {
  IconBookmarks,
  IconBooks,
  IconLayoutDashboard,
  IconPencilPlus,
  IconPhoto,
  IconSettings,
  IconShieldLock,
  IconSparkles,
  IconUsers,
} from '@tabler/icons-vue'

import { useSession } from './auth/session'

import { guard, navGroups, navItems, router, type NavItem } from './router'

describe('navItems', () => {
  it('lists workspace pages once, in order, including the empty-path home route', () => {
    expect(navItems(router.getRoutes())).toEqual([
      { key: 'home', label: '概览', group: '工作台', icon: IconLayoutDashboard },
      { key: 'create', label: '创作', group: '内容', icon: IconPencilPlus },
      { key: 'works', label: '作品库', group: '内容', icon: IconBooks },
      { key: 'media', label: '素材', group: '内容', icon: IconPhoto },
      { key: 'assistant', label: 'AI 助手', group: '内容', icon: IconSparkles },
      { key: 'sources', label: '资料', group: '内容', icon: IconBookmarks },
      { key: 'settings', label: '设置', group: '管理', icon: IconSettings, adminOnly: true },
      { key: 'admin-users', label: '用户', group: '系统管理', icon: IconUsers, superadminOnly: true },
      { key: 'admin-system', label: '注册与登录', group: '系统管理', icon: IconShieldLock, superadminOnly: true },
    ])
  })

  it('keeps pages without a nav entry out of the navigation', () => {
    const keys = navItems(router.getRoutes()).map((item) => item.key)
    expect(router.hasRoute('editor')).toBe(true)
    expect(router.hasRoute('account')).toBe(true)
    expect(keys).not.toContain('editor')
    expect(keys).not.toContain('account')
    expect(keys).not.toContain('work')
  })

  it('groups entries under their heading, keeping the order of first appearance', () => {
    const item = (key: string, group: string): NavItem => ({ key, label: key, group })
    expect(navGroups([item('a', '工作台'), item('b', '内容'), item('c', '工作台')])).toEqual([
      { group: '工作台', items: [item('a', '工作台'), item('c', '工作台')] },
      { group: '内容', items: [item('b', '内容')] },
    ])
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
      user: { id: 'u', email: 'a@b.c', display_name: 'A', is_superadmin: false },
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
})
