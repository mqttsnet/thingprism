import { describe, expect, it } from 'vitest'

import { untilText } from '@/shared/lib/time'

import { burnProjection, expectedRemaining, isStaleQuota, paceOf, resetQuestion, resetsText } from './quota'

const NOW = new Date('2026-12-30T12:00:00Z')

describe('quota pace and staleness', () => {
  it('computes even-use expected remaining percent from window duration and reset time', () => {
    // 2.5 hours left out of a 5-hour window => 50% expected remaining.
    expect(expectedRemaining({ kind: 'five_hour', resets_at: '2026-12-30T14:30:00Z' }, NOW)).toBe(50)
    // Past reset or credits window => null (never guess).
    expect(expectedRemaining({ kind: 'five_hour', resets_at: '2026-12-30T11:00:00Z' }, NOW)).toBeNull()
    expect(expectedRemaining({ kind: 'credits', resets_at: '2026-12-30T14:30:00Z' }, NOW)).toBeNull()
  })

  it('classifies burn pace as fast, steady, or reserve', () => {
    const resets_at = '2026-12-30T14:30:00Z' // expected = 50%
    expect(paceOf({ kind: 'five_hour', remaining: 25, resets_at }, NOW)).toEqual({ expected: 50, kind: 'fast', diff: -25 })
    expect(paceOf({ kind: 'five_hour', remaining: 48, resets_at }, NOW)).toEqual({ expected: 50, kind: 'steady', diff: -2 })
    expect(paceOf({ kind: 'five_hour', remaining: 75, resets_at }, NOW)).toEqual({ expected: 50, kind: 'reserve', diff: 25 })
  })

  it('projects exhaustion time when burning faster than window reset and flags expiring unused quota', () => {
    // 2.5h elapsed out of 5h, 75% used (25% left) => eta = (25/75) * 2.5h = 50 min (< 2.5h left)
    const fast = burnProjection({ kind: 'five_hour', remaining: 25, resets_at: '2026-12-30T14:30:00Z' }, NOW)
    expect(fast?.kind).toBe('exhausts')
    if (fast?.kind === 'exhausts') {
      expect(new Date(fast.at).getTime() - NOW.getTime()).toBeCloseTo(50 * 60_000, -2)
    }

    // 30m left of 5h (10% left <= 20%) with 65% remaining => unused expiring hint
    const unused = burnProjection({ kind: 'five_hour', remaining: 65, resets_at: '2026-12-30T12:30:00Z' }, NOW)
    expect(unused).toEqual({ kind: 'unused', remaining: 65 })

    // Steady pace (50% left at midpoint) => no warning
    expect(burnProjection({ kind: 'five_hour', remaining: 50, resets_at: '2026-12-30T14:30:00Z' }, NOW)).toBeNull()
  })

  it('marks stale readings and non-hint errors as stale, but ignores informational hints', () => {
    expect(isStaleQuota({ stale: true, error: null } as never)).toBe(true)
    expect(isStaleQuota({ stale: false, error: { code: 'vendor_busy', text: '', params: {} } } as never)).toBe(true)
    expect(isStaleQuota({ stale: false, error: { code: 'quota_when_asked', text: '', params: {} } } as never)).toBe(false)
    expect(isStaleQuota(null)).toBe(false)
  })
})

describe('what a vendor has given to fill the quota up at once', () => {
  const now = new Date('2027-01-05T12:00:00Z')
  const said = (resets: object | null | undefined) => resetsText({ quota: { windows: [], resets } as never }, now)

  it('says how often and when the first one lapses, and nothing where there is none', () => {
    expect(said({ count: 2, until: '2027-01-08T12:00:00Z' })).toBe(`可以重置 2 次 · 最早${untilText('2027-01-08T12:00:00Z', now)}过期`)
    expect(said({ count: 1, until: '2027-01-08T12:00:00Z' })).toBe(`可以重置 1 次 · ${untilText('2027-01-08T12:00:00Z', now)}过期`)
    expect(said({ count: 1, until: null })).toBe('可以重置 1 次')
    expect(said(null)).toBe('')
    expect(said(undefined)).toBe('')
    expect(resetsText({ quota: null }, now)).toBe('')
  })
})

describe('what is asked before a reset is used', () => {
  const now = new Date('2027-01-05T12:00:00Z')
  const asked = (five: number | null, week: number) => {
    const window = (kind: string, remaining: number | null) => ({ kind, scope: '', remaining, amount: null, resets_at: null })
    const quota = { windows: [window('five_hour', five), window('week', week)], resets: { count: 2, until: null } }
    return resetQuestion({ name: '公司', provider: 'x', quota } as never, '某某公司 · me@example.com', now)
  }

  it('says for whom, what is left, how many there are and that it is for good', () => {
    const question = asked(0, 12)
    expect(question.title).toBe('给「公司」用一次额度重置？')
    expect(question.description.split('\n')).toEqual(['某某公司 · me@example.com', '现在还剩：5 时 0%、本周 12%', '可以重置 2 次', '用掉以后不能撤回'])
    expect(question.action).toBe('用一次')
  })

  it('warns whoever still has plenty of everything', () => {
    expect(asked(80, 66).description).toContain('额度还剩不少')
    expect(asked(80, 12).description).not.toContain('额度还剩不少')
    expect(asked(null, 66).description).toContain('额度还剩不少')
  })
})
