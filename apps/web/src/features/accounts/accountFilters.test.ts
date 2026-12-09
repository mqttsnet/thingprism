import { describe, expect, it } from 'vitest'

import { filterFromQuery, filterToQuery, isFiltered, matches, NO_FILTER } from './accountFilters'
import type { Account } from './api'

function account(over: Partial<Account> = {}, env: Partial<Account['environment']> = {}): Account {
  return {
    id: 'a1',
    platform: 'douyin',
    name: '抖音主号',
    platform_uid: 'dy_001',
    status: 'active',
    status_label: '正常',
    status_reason: null,
    tags: ['矩阵'],
    owner_id: null,
    owner_name: null,
    notes: '活动号',
    paused: false,
    paused_reason: null,
    last_login_at: null,
    lease: null,
    can_use: true,
    grants: [],
    created_at: '2026-12-01T00:00:00Z',
    environment: {
      id: 'e1',
      runner_id: 'r1',
      runner_name: '本机',
      runner_online: true,
      proxy_id: null,
      proxy_name: null,
      locale: 'zh-CN',
      timezone: 'Asia/Shanghai',
      viewport_width: 1280,
      viewport_height: 800,
      block_on_exit_change: false,
      exit_ip: null,
      exit_location: null,
      exit_checked_at: null,
      exit_changed: false,
      previous_exit_ip: null,
      last_started_at: null,
      ...env,
    },
    ...over,
  }
}

describe('account filters', () => {
  it('searches name, platform ID, notes and tags', () => {
    for (const q of ['主号', 'DY_0', '活动', '矩阵']) expect(matches(account(), { ...NO_FILTER, q })).toBe(true)
    expect(matches(account(), { ...NO_FILTER, q: '快手' })).toBe(false)
  })

  it('filters by state, tag, owner and runner', () => {
    const offline = account({}, { runner_online: false })
    expect(matches(account(), { ...NO_FILTER, state: 'ready' })).toBe(true)
    expect(matches(offline, { ...NO_FILTER, state: 'ready' })).toBe(false)
    expect(matches(offline, { ...NO_FILTER, state: 'offline' })).toBe(true)
    expect(matches(account({ paused: true }), { ...NO_FILTER, state: 'paused' })).toBe(true)
    expect(matches(account(), { ...NO_FILTER, tag: '主推' })).toBe(false)
    expect(matches(account(), { ...NO_FILTER, owner: 'none' })).toBe(true)
    expect(matches(account({ owner_id: 'u1' }), { ...NO_FILTER, owner: 'u1' })).toBe(true)
    expect(matches(account({ owner_id: 'u1' }), { ...NO_FILTER, owner: 'none' })).toBe(false)
    expect(matches(account(), { ...NO_FILTER, runner: 'r2' })).toBe(false)
  })

  it('round-trips through the URL and keeps other query keys', () => {
    const f = { ...NO_FILTER, q: '主号', state: 'paused' }
    const query = filterToQuery(f, { view: 'list', tag: 'old' })
    expect(query).toEqual({ view: 'list', q: '主号', state: 'paused' })
    expect(filterFromQuery(query)).toEqual(f)
    expect(isFiltered(NO_FILTER)).toBe(false)
    expect(isFiltered(f)).toBe(true)
  })
})
