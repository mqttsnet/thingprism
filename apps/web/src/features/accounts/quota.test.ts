import { describe, expect, it } from 'vitest'

import { expectedRemaining, isStaleQuota, paceOf } from './quota'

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

  it('marks stale readings and non-hint errors as stale, but ignores informational hints', () => {
    expect(isStaleQuota({ stale: true, error: null } as never)).toBe(true)
    expect(isStaleQuota({ stale: false, error: { code: 'vendor_busy', text: '', params: {} } } as never)).toBe(true)
    expect(isStaleQuota({ stale: false, error: { code: 'quota_when_asked', text: '', params: {} } } as never)).toBe(false)
    expect(isStaleQuota(null)).toBe(false)
  })
})
