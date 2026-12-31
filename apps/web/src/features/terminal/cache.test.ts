import { afterEach, describe, expect, it, vi } from 'vitest'

import { createTerminalCache, type CachedTerminal } from './cache'

function fakeEntry(key: string): CachedTerminal & { disposed: boolean; removed: boolean } {
  const state = { disposed: false, removed: false }
  const entry = {
    key,
    terminal: {
      dispose: () => {
        state.disposed = true
      },
    } as CachedTerminal['terminal'],
    fit: {} as CachedTerminal['fit'],
    element: {
      remove: () => {
        state.removed = true
      },
    } as unknown as HTMLElement,
    hooks: {
      onKey: () => true,
      onData: () => undefined,
      onLink: () => undefined,
    },
    get disposed() {
      return state.disposed
    },
    get removed() {
      return state.removed
    },
  }
  return entry
}

describe('terminal scrollback cache', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('parks and returns the same instance without disposing it', () => {
    const cache = createTerminalCache({ max: 2, idleMs: 10_000 })
    const entry = fakeEntry('w1:win1')
    cache.park(entry)
    expect(entry.removed).toBe(true)
    expect(entry.disposed).toBe(false)
    expect(cache.size()).toBe(1)

    const restored = cache.take('w1:win1')
    expect(restored).toBe(entry)
    expect(cache.size()).toBe(0)
    expect(entry.disposed).toBe(false)
  })

  it('evicts and disposes the oldest parked terminal when over capacity', () => {
    const cache = createTerminalCache({ max: 2, idleMs: 10_000 })
    const a = fakeEntry('w1:a')
    const b = fakeEntry('w1:b')
    const c = fakeEntry('w1:c')
    cache.park(a)
    cache.park(b)
    cache.park(c)

    expect(a.disposed).toBe(true)
    expect(b.disposed).toBe(false)
    expect(c.disposed).toBe(false)
    expect(cache.size()).toBe(2)
  })

  it('disposes parked terminals after the idle timeout', () => {
    vi.useFakeTimers()
    const cache = createTerminalCache({ max: 2, idleMs: 5_000 })
    const a = fakeEntry('w1:a')
    cache.park(a)
    vi.advanceTimersByTime(5_000)
    expect(a.disposed).toBe(true)
    expect(cache.size()).toBe(0)
  })
})
