import { describe, expect, it } from 'vitest'

import type { Account } from './api'
import { isCooling, matchesFilter, NO_FILTER, sortAccounts } from './filters'
import type { StateContext } from './state'

const context: StateContext = { proxies: new Map(), lowPercent: 20, now: new Date('2026-12-27T10:00:00Z') }
const account = {
  id: '1',
  vendor_id: 'v',
  name: '工作',
  email: 'chen.wei@example.com',
  note: '',
  tags: ['主力'],
  status: 'ok',
  expires_on: null,
  pool_id: null,
  proxy_id: null,
  cooldown_until: null,
  resting_models: [],
  quota: null,
  last_used_at: null,
} as unknown as Account

const found = (change: Partial<typeof NO_FILTER>, names?: string[]) => matchesFilter(account, { ...NO_FILTER, ...change }, context, names)

describe('the account filter', () => {
  it('finds by name, e-mail, tag and tool, in any order', () => {
    for (const query of ['', '工作', 'CHEN', '主力', 'chen 工作']) expect(found({ query })).toBe(true)
    expect(found({ query: 'codex' })).toBe(false)
    expect(found({ query: 'codex' }, ['Codex'])).toBe(true)
  })

  it('narrows by vendor, tag, cooling, unpooled and attention status', () => {
    expect(found({ vendor: 'v' })).toBe(true)
    expect(found({ vendor: 'other' })).toBe(false)
    expect(found({ tag: '主力' })).toBe(true)
    expect(found({ tag: '备用' })).toBe(false)
    expect(found({ status: 'unpooled' })).toBe(true)
    expect(found({ status: 'attention' })).toBe(false)
    expect(matchesFilter({ ...account, status: 'needs_login' }, { ...NO_FILTER, status: 'attention' }, context)).toBe(true)
    expect(matchesFilter({ ...account, status: 'paused' }, { ...NO_FILTER, status: 'paused' }, context)).toBe(true)
    const cooling = { ...account, cooldown_until: '2026-12-27T10:15:00Z' }
    expect(isCooling(cooling, context.now)).toBe(true)
    expect(matchesFilter(cooling, { ...NO_FILTER, status: 'cooling' }, context)).toBe(true)
  })

  it('sorts by quota descending, earliest reset, attention first, and most recent', () => {
    const high = {
      ...account,
      id: 'high',
      quota: { windows: [{ scope: 'all', kind: 'five_hour', remaining: 90, resets_at: '2026-12-27T14:00:00Z' }] },
      last_used_at: '2026-12-27T08:00:00Z',
    } as unknown as Account
    const lowSoon = {
      ...account,
      id: 'low-soon',
      quota: { windows: [{ scope: 'all', kind: 'five_hour', remaining: 15, resets_at: '2026-12-27T11:00:00Z' }] },
      last_used_at: '2026-12-27T09:30:00Z',
    } as unknown as Account
    const broken = {
      ...account,
      id: 'broken',
      status: 'needs_login',
      quota: null,
      last_used_at: null,
    } as unknown as Account

    expect(sortAccounts([lowSoon, broken, high], 'quota_desc', context).map((a) => a.id)).toEqual(['high', 'low-soon', 'broken'])
    expect(sortAccounts([high, broken, lowSoon], 'reset_asc', context).map((a) => a.id)).toEqual(['low-soon', 'high', 'broken'])
    expect(sortAccounts([high, broken, lowSoon], 'attention_first', context)[0]!.id).toBe('broken')
    expect(sortAccounts([high, broken, lowSoon], 'recent', context).map((a) => a.id)).toEqual(['low-soon', 'high', 'broken'])
  })
})
