import { describe, expect, it } from 'vitest'

import type { UsageRow } from '@/features/usage/api'

import type { Pool } from './api'
import { memberLoadShares, resettable } from './members'

const row = (id: string, total: number, requests: number): UsageRow => ({
  id,
  name: id,
  provider: 'openai',
  requests,
  total: { input: 0, output: 0, cache_read: 0, cache_write: 0, total },
})

describe('memberLoadShares', () => {
  it('computes 7-day proportional shares across active pool members', () => {
    const pool = {
      members: [
        { account_id: 'a', position: 0 },
        { account_id: 'b', position: 1 },
        { account_id: 'c', position: 2 },
      ],
    } as Pick<Pool, 'members'>
    const accounts = new Map([
      ['a', { name: 'Primary', color: '1' }],
      ['b', { name: 'Secondary', color: '2' }],
      ['c', { name: 'Idle', color: '3' }],
    ])
    const out = memberLoadShares(pool, [row('a', 7500, 10), row('b', 2500, 5)], accounts, (c) => `#${c}`)
    expect(out.totalTokens).toBe(10000)
    expect(out.totalRequests).toBe(15)
    expect(out.items.map((i) => [i.name, i.pct])).toEqual([
      ['Primary', 75],
      ['Secondary', 25],
    ])
    expect(out.shares).toHaveLength(2)
  })
})

describe('accounts that can be filled up at once', () => {
  const account = (id: string, count: number | null) =>
    ({ id, name: id, logins: [{ account_id: id, quota: { windows: [], resets: count === null ? null : { count, until: null } } }] }) as never
  const accounts = new Map([['a', account('a', 2)], ['b', account('b', null)], ['c', account('c', 1)]])
  const pool = (next: string | null, paused = false) =>
    ({ next_account_id: next, members: ['a', 'b', 'c'].map((id) => ({ account_id: id, paused: paused && id === 'c' })) }) as never

  it('are named only when the pool has nobody left', () => {
    expect(resettable(pool('b'), accounts)).toEqual([])
    expect(resettable(pool(null), accounts)).toEqual([{ id: 'a', name: 'a', count: 2 }, { id: 'c', name: 'c', count: 1 }])
    expect(resettable(pool(null, true), accounts)).toEqual([{ id: 'a', name: 'a', count: 2 }])
  })
})
