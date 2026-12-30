import { describe, expect, it } from 'vitest'

import { nowOf } from './activity'
import { SAMPLES, seedSamples } from './useMinute'

describe('last-minute sparkline sample seeding', () => {
  it('returns a flat baseline of SAMPLES points when no activity is loaded yet', () => {
    const seeded = seedSamples(null, 100_000)
    expect(seeded).toHaveLength(SAMPLES)
    expect(seeded.every((n) => n === 0)).toBe(true)
  })

  it('reconstructs rolling 60-second totals from server minute history on first paint', () => {
    const at = 120_000
    const now = nowOf(
      {
        sources: [],
        minute: [
          { ago: 40, tokens: 1200 },
          { ago: 10, tokens: 800 },
        ],
        today: { tokens: 2000, requests: 2 },
      },
      at,
    )
    const seeded = seedSamples(now, at)
    expect(seeded).toHaveLength(SAMPLES)
    // Early buckets before the 40s-ago request are still 0; newest bucket includes both requests.
    expect(seeded[0]).toBe(0)
    expect(seeded.at(-1)).toBe(2000)
    // Middle bucket (~20s ago) contains the 40s-ago request only.
    expect(seeded[Math.floor(SAMPLES / 2)]).toBe(1200)
  })
})
