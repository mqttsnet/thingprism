import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'
import type { StateContext } from '@/features/accounts/state'
import type { Pool } from '@/features/pools/api'

import type { Source } from './activity'
import { accountRows, MOST_ROWS, poolRows, rowOf } from './rows'

const context: StateContext = { proxies: new Map([['down', { state: 'down' as const }]]), lowPercent: 20, now: new Date('2026-12-27T10:00:00Z') }
const account = (id: string, fields: Partial<Account> = {}) =>
  ({ id, name: id, status: 'ok', proxy_id: null, cooldown_until: null, quota: null, logins: [{ account_id: `${id}-login` }], ...fields }) as unknown as Account
const pool = (id: string, ...ids: string[]) =>
  ({ id, name: id, members: ids.map((m) => ({ account_id: `${m}-login` })), next_account_id: `${ids[0]}-login` }) as unknown as Pool
const source = (name: string, accountId: string, poolId: string | null = null) =>
  ({ id: name, name, account_id: `${accountId}-login`, pool_id: poolId, state: 'busy' }) as unknown as Source

const many = Array.from({ length: 10 }, (_, i) => account(`a${i}`))
const byId = new Map(many.flatMap((a) => a.logins.map((l) => [l.account_id, a] as const)))

describe('the rows by account', () => {
  it('always have what is in use, then what is in a pool, in the order of the list', () => {
    const rows = accountRows(many, [pool('p', 'a8')], [source('窗口', 'a9')], context)
    expect(rows).toHaveLength(MOST_ROWS)
    expect(rows.map((r) => r.account.id)).toEqual(['a0', 'a1', 'a2', 'a3', 'a4', 'a8', 'a9'])
    expect(rows.at(-1)!.users).toEqual(['窗口'])
  })

  it('leave out what is paused, and say what is stuck', () => {
    const list = [account('off', { status: 'paused' }), account('out', { status: 'needs_login' }), account('cut', { proxy_id: 'down' }), account('ok')]
    expect(accountRows(list, [], [], context).map((r) => [r.account.id, r.stuck])).toEqual([
      ['out', true],
      ['cut', true],
      ['ok', false],
    ])
  })
})

describe('the rows by pool', () => {
  const pools = [pool('p', 'a0', 'a1'), pool('empty')]
  const sources = [source('窗口', 'a1', 'p'), source('应用', 'a7')]
  const rows = poolRows(many, byId, pools, sources, context)

  it('are the pools that have members, then a few accounts outside, those in use first', () => {
    expect(rows.map((r) => r.key)).toEqual(['pool:p', 'account:a7', 'account:a2', 'account:a3'])
    expect(rows[0]).toMatchObject({ users: ['窗口'], current: { id: 'a1' } })
  })

  it('lead a source to its pool, or to its account', () => {
    expect(rowOf(rows, sources[0]!)?.key).toBe('pool:p')
    expect(rowOf(rows, sources[1]!)?.key).toBe('account:a7')
    expect(rowOf(accountRows(many, pools, sources, context), sources[0]!)?.key).toBe('account:a1')
    expect(rowOf(rows, source('x', 'a9'))).toBeUndefined()
  })
})
