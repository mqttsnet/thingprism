import { describe, expect, it } from 'vitest'

import { minuteOf, nowOf, settling, shownSources, todayOf, withAccount, withAnswer, withSource, type Source } from './activity'

const source = (id: string, fields: Partial<Source> = {}): Source => ({
  id,
  kind: 'window',
  name: id,
  tool: 'codex',
  account_id: 'a',
  pool_id: null,
  state: 'busy',
  reason: null,
  minute_tokens: 0,
  ...fields,
})
const T = 1_000_000
const start = nowOf({ sources: [source('w', { minute_tokens: 600 }), source('x')], minute_tokens: 900, today: { tokens: 5000, requests: 10 } }, T)

describe('what is going on', () => {
  it('adds what is heard to what the server said', () => {
    const now = withAnswer(start, { at: T + 1000, source: 'w', tokens: 1200, count: 2 })
    expect(todayOf(now)).toEqual({ tokens: 6200, requests: 12 })
    expect(minuteOf(now, T + 1000, now.sources[0])).toBe(590 + 1200)
    expect(minuteOf(now, T + 1000)).toBe(885 + 1200)
    expect(minuteOf(now, T + 1000, now.sources[1])).toBe(0)
  })

  it('forgets a minute later, and then nothing moves any more', () => {
    const now = withAnswer(start, { at: T + 1000, source: 'w', tokens: 1200, count: 1 })
    expect(settling(now, T + 60_500)).toBe(true)
    expect(minuteOf(now, T + 61_000)).toBe(0)
    expect(settling(now, T + 61_000)).toBe(false)
    expect(todayOf(now).tokens).toBe(6200)
  })

  it('takes in a source that is new, keeps the place of one that changes, drops one that is gone', () => {
    const more = withSource(start, source('y'))
    expect(more.sources.map((s) => s.id)).toEqual(['w', 'x', 'y'])
    const waiting = withSource(more, source('w', { state: 'waiting' }))
    expect(waiting.sources[0]).toMatchObject({ id: 'w', state: 'waiting', minute_tokens: 600 })
    expect(withSource(waiting, source('x', { state: 'gone' })).sources.map((s) => s.id)).toEqual(['w', 'y'])
  })

  it('goes on with another account', () => {
    expect(withAccount(start, 'w', 'b').sources.map((s) => s.account_id)).toEqual(['b', 'a'])
  })

  it('shows those that work before those that are only open, in their order', () => {
    const list = [source('1', { state: 'idle' }), source('2', { state: 'open' }), source('3'), source('4', { state: 'cut' })]
    expect(shownSources(list, 3).map((s) => s.id)).toEqual(['1', '3', '4'])
    expect(shownSources(list, 9)).toHaveLength(4)
  })
})
