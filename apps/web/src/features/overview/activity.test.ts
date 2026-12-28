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
  ...fields,
})
const T = 1_000_000
const start = nowOf({ sources: [source('w', { minute: [{ ago: 40, tokens: 600 }] }), source('x')], minute: [{ ago: 40, tokens: 600 }, { ago: 5, tokens: 300 }], today: { tokens: 5000, requests: 10 } }, T)

describe('what is going on', () => {
  it('adds what is heard to what the server said', () => {
    const now = withAnswer(start, { at: T + 1000, source: 'w', tokens: 1200, count: 2 })
    expect(todayOf(now)).toEqual({ tokens: 6200, requests: 12 })
    expect(minuteOf(now, T + 1000, now.sources[0])).toBe(600 + 1200)
    expect(minuteOf(now, T + 1000)).toBe(900 + 1200)
    expect(minuteOf(now, T + 1000, now.sources[1])).toBe(0)
  })

  it('counts each answer until it is a minute old, never a part of it', () => {
    expect([19_000, 20_500, 54_000, 55_500].map((ms) => minuteOf(start, T + ms))).toEqual([900, 300, 300, 0])
    expect(minuteOf(start, T + 19_000, start.sources[0])).toBe(600)
    expect(minuteOf(start, T + 20_500, start.sources[0])).toBe(0)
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
    expect(waiting.sources[0]).toMatchObject({ id: 'w', state: 'waiting' })
    expect(minuteOf(waiting, T, waiting.sources[0])).toBe(600)
    expect(withSource(waiting, source('x', { state: 'gone' })).sources.map((s) => s.id)).toEqual(['w', 'y'])
  })

  it('goes on with another account', () => {
    expect(withAccount(start, 'w', 'b').sources.map((s) => s.account_id)).toEqual(['b', 'a'])
  })

  it('keeps the account an application used last, and none for a window that has none', () => {
    const app = withAccount(withSource(start, source('app', { kind: 'app', account_id: null })), 'app', 'b')
    const idle = withSource(app, source('app', { kind: 'app', account_id: null, state: 'idle' }))
    expect(idle.sources.at(-1)).toMatchObject({ state: 'idle', account_id: 'b' })
    expect(withSource(start, source('w', { account_id: null })).sources[0]!.account_id).toBeNull()
  })

  it('shows those that work before those that are only open, in their order', () => {
    const list = [source('1', { state: 'idle' }), source('2', { state: 'open' }), source('3'), source('4', { state: 'cut' })]
    expect(shownSources(list, 3).map((s) => s.id)).toEqual(['1', '3', '4'])
    expect(shownSources(list, 9)).toHaveLength(4)
  })
})
