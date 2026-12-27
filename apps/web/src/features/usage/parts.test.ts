import { describe, expect, it } from 'vitest'

import type { TokenCount, Usage } from './api'
import { cachedPercent, columns, partShares, providersOf } from './parts'

const count = (input: number, cache_read: number, cache_write: number, output: number, reasoning = 0): TokenCount => ({
  input,
  cache_read,
  cache_write,
  output,
  reasoning,
  total: input + cache_read + cache_write + output,
})

describe('what tokens are spent on', () => {
  it('adds up to the whole, with thinking inside the output', () => {
    const shares = partShares(count(20, 60, 0, 20, 15), (part) => part)
    expect(shares.map((s) => [s.key, s.size])).toEqual([
      ['input', 20],
      ['cache_read', 60],
      ['output', 20],
    ])
    expect(partShares(count(0, 0, 0, 0), String)).toEqual([])
  })

  it('knows how much came from the cache', () => {
    expect(cachedPercent({ input: 25, cache_read: 75 })).toBe(75)
    expect(cachedPercent({ input: 0, cache_read: 0 })).toBeNull()
  })
})

describe('the chart', () => {
  const series = [
    { at: '1', label: '', by_provider: { codex: 10, claude: 30 } },
    { at: '2', label: '', by_provider: { codex: 15, idle: 0 } },
    { at: '3', label: '', by_provider: {} },
  ] as unknown as Usage['series']

  it('gives each provider the same colour in every column, the largest first', () => {
    expect(providersOf(series)).toEqual(['claude', 'codex'])
    const [first, second, third] = columns(series, providersOf(series))
    expect(first!.pieces.map((p) => [p.provider, p.height])).toEqual([
      ['claude', 75],
      ['codex', 25],
    ])
    expect(second!.pieces.map((p) => [p.provider, p.height, p.color])).toEqual([['codex', 37.5, first!.pieces[1]!.color]])
    expect(third).toMatchObject({ total: 0, pieces: [] })
  })
})
