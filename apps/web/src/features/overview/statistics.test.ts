import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'
import type { Usage, UsagePoint } from '@/features/usage/api'

import { busiest, comparison, curvePath, hoursOf, nextResets, withoutResets } from './statistics'

const count = (total: number) => ({ total, input: total, output: 0, cache_read: 0, cache_write: 0, reasoning: null })
const before = (total: number): Usage['before'] => ({ total: count(total), requests: 1, unknown_requests: 0 })
const point = (total: number, i: number) => ({ at: `2026-12-27T0${i}:00:00Z`, label: `${i}`, total: count(total), by_provider: {} }) as UsagePoint

describe('today against yesterday', () => {
  it('says how much more or less, and nothing without a yesterday', () => {
    expect(comparison(112, before(100))).toEqual({ kind: 'more', value: 12 })
    expect(comparison(80, before(100))).toEqual({ kind: 'less', value: 20 })
    expect(comparison(1001, before(1000))).toEqual({ kind: 'same', value: 0 })
    expect(comparison(5000, before(100))).toEqual({ kind: 'times', value: 50 })
    expect(comparison(5000, null)).toBeNull()
    expect(comparison(5000, before(0))).toBeNull()
  })
})

describe('the hours of today', () => {
  const hours = hoursOf([point(0, 0), point(400, 1), point(100, 2)], 100)

  it('are always 24, with what was heard since in the last one', () => {
    expect(hours).toHaveLength(24)
    expect(hours.slice(0, 4).map((h) => [h.tokens, h.height, h.state])).toEqual([
      [0, 0, 'past'],
      [400, 100, 'past'],
      [200, 50, 'now'],
      [0, 0, 'ahead'],
    ])
    expect(busiest(hours)?.hour).toBe(1)
    expect(busiest(hoursOf([], 0))).toBeUndefined()
  })
})

describe('the next resets', () => {
  const account = (id: string, remaining: number | null, at: string | null, status = 'ok') =>
    ({ id, status, quota: { windows: [{ kind: 'five_hour', scope: '', remaining, amount: null, resets_at: at }] } }) as unknown as Account

  it('come in their order, without those that are full, unknown, over or signed out', () => {
    const list = [
      account('late', 40, '2026-12-27T14:00:00Z'),
      account('soon', 0, '2026-12-27T10:30:00Z'),
      account('full', 100, '2026-12-27T10:10:00Z'),
      account('unknown', null, '2026-12-27T10:10:00Z'),
      account('over', 10, '2026-12-27T09:00:00Z'),
      account('out', 10, '2026-12-27T11:00:00Z', 'needs_login'),
    ]
    expect(nextResets(list, new Date('2026-12-27T10:00:00Z'), 4).map((r) => r.account.id)).toEqual(['soon', 'late'])
  })
})

describe('no next reset', () => {
  const account = (remaining: number | null) => ({ quota: { windows: [{ kind: 'week', scope: '', remaining, amount: null, resets_at: null }] } }) as unknown as Account

  it('is only called full when every known quota is', () => {
    expect(withoutResets([account(100), account(null)])).toBe('full')
    expect(withoutResets([account(null)])).toBe('unknown')
    expect(withoutResets([account(100), account(40)])).toBe('unknown')
    expect(withoutResets([])).toBe('unknown')
  })
})

describe('the small curve', () => {
  it('grows from the right and needs two points', () => {
    expect(curvePath([5], 76, 24, 30)).toBe('')
    expect(curvePath([0, 10], 58, 24, 30)).toBe('M56.0 21.0L58.0 3.0')
  })
})
