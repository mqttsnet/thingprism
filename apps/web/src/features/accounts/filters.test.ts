import { describe, expect, it } from 'vitest'

import type { Account } from './api'
import { matchesFilter, NO_FILTER } from './filters'
import type { StateContext } from './state'

const context: StateContext = { proxies: new Map(), lowPercent: 20, now: new Date('2026-12-27T10:00:00Z') }
const account = {
  vendor_id: 'v',
  name: '工作',
  email: 'chen.wei@example.com',
  note: '',
  tags: ['主力'],
  status: 'ok',
  expires_on: null,
  proxy_id: null,
  cooldown_until: null,
  quota: null,
} as unknown as Account

const found = (change: Partial<typeof NO_FILTER>, names?: string[]) => matchesFilter(account, { ...NO_FILTER, ...change }, context, names)

describe('the account filter', () => {
  it('finds by name, e-mail, tag and tool, in any order', () => {
    for (const query of ['', '工作', 'CHEN', '主力', 'chen 工作']) expect(found({ query })).toBe(true)
    expect(found({ query: 'codex' })).toBe(false)
    expect(found({ query: 'codex' }, ['Codex'])).toBe(true)
  })

  it('narrows by vendor and by what needs somebody', () => {
    expect(found({ vendor: 'v' })).toBe(true)
    expect(found({ vendor: 'other' })).toBe(false)
    expect(found({ status: 'attention' })).toBe(false)
    expect(matchesFilter({ ...account, status: 'needs_login' }, { ...NO_FILTER, status: 'attention' }, context)).toBe(true)
    expect(matchesFilter({ ...account, status: 'paused' }, { ...NO_FILTER, status: 'paused' }, context)).toBe(true)
  })
})
