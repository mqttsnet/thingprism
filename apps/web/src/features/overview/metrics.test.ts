import { describe, expect, it } from 'vitest'

import {
  DEFAULT_OVERVIEW_METRICS,
  moveMetric,
  parseMetricList,
  reorderMetric,
  serializeMetricList,
  toggleMetric,
} from './metrics'

describe('dashboard metrics customization', () => {
  it('parses valid persisted lists, deduplicates, and falls back when empty or invalid', () => {
    expect(parseMetricList('tokens,usable,tokens,unknown', DEFAULT_OVERVIEW_METRICS)).toEqual(['tokens', 'usable'])
    expect(parseMetricList('', DEFAULT_OVERVIEW_METRICS)).toEqual([...DEFAULT_OVERVIEW_METRICS])
    expect(parseMetricList('bad,ids', ['tokens'], 4)).toEqual(['tokens'])
  })

  it('caps parsed lists to max items', () => {
    expect(parseMetricList('usable,pools,tokens,minute,proxies,requests', DEFAULT_OVERVIEW_METRICS, 4)).toEqual([
      'usable',
      'pools',
      'tokens',
      'minute',
    ])
  })

  it('toggles metrics without allowing an empty list or exceeding max', () => {
    expect(toggleMetric(['usable'], 'usable')).toEqual(['usable'])
    expect(toggleMetric(['usable', 'pools'], 'pools')).toEqual(['usable'])
    expect(toggleMetric(['usable'], 'proxies')).toEqual(['usable', 'proxies'])
    expect(toggleMetric(['usable', 'pools', 'tokens', 'minute'], 'proxies', 4)).toEqual(['usable', 'pools', 'tokens', 'minute'])
  })

  it('reorders metrics within bounds and serializes cleanly', () => {
    const moved = moveMetric(['usable', 'pools', 'tokens'], 'tokens', -1)
    expect(moved).toEqual(['usable', 'tokens', 'pools'])
    expect(moveMetric(moved, 'usable', -1)).toEqual(moved)
    expect(serializeMetricList(moved)).toBe('usable,tokens,pools')
    expect(reorderMetric(['usable', 'pools', 'tokens', 'minute'], 'minute', 'pools')).toEqual([
      'usable',
      'minute',
      'pools',
      'tokens',
    ])
  })
})
