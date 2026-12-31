import { describe, expect, it } from 'vitest'

import type { PoolMember } from './api'
import { orderRows, reorder, withAccounts } from './order'

const member = (account_id: string, position: number, backup = false): PoolMember =>
  ({ account_id, position, backup, paused: false, limit_five_hour: null, state: 'idle', used_by: [] }) as unknown as PoolMember

const names = (members: readonly { account_id: string; backup: boolean }[]) => members.map((m) => m.account_id + (m.backup ? '*' : ''))

describe('the order of a pool', () => {
  const members = [member('b', 1), member('d', 3, true), member('a', 0), member('c', 2)]
  const rows = orderRows(members)

  it('lists the ones used first above the line', () => {
    expect(rows.map((r) => (r.kind === 'line' ? '-' : r.member.account_id))).toEqual(['a', 'b', 'c', '-', 'd'])
  })

  it('moves a member within its part', () => {
    expect(names(reorder(rows, 2, 0))).toEqual(['c', 'a', 'b', 'd*'])
  })

  it('makes a member a backup by taking it over the line, and back', () => {
    expect(names(reorder(rows, 0, 3))).toEqual(['b', 'c', 'a*', 'd*'])
    expect(names(reorder(rows, 4, 3))).toEqual(['a', 'b', 'c', 'd'])
  })

  it('stays inside the list', () => {
    expect(names(reorder(rows, 0, -5))).toEqual(['a', 'b', 'c', 'd*'])
    expect(names(reorder(rows, 0, 99))).toEqual(['b', 'c', 'd*', 'a*'])
  })

  it('keeps places and settings when members are chosen anew', () => {
    const tuned = [{ ...member('a', 0), limit_five_hour: 30, weight: 4, max_concurrency: 2 }, member('b', 1), member('d', 2, true)]
    const next = withAccounts(tuned, new Set(['d', 'x', 'a']))
    expect(names(next)).toEqual(['a', 'd*', 'x'])
    expect(next[0]!.limit_five_hour).toBe(30)
    expect(next[0]!.weight).toBe(4)
    expect(next[0]!.max_concurrency).toBe(2)
    expect(next[2]!.weight).toBe(1)
    expect(next[2]!.max_concurrency).toBeNull()
  })
})
