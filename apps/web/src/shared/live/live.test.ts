import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, effectScope, type EffectScope } from 'vue'

import { POSITION_HEADER, positionMiddleware } from '../api/livePosition'
import { connectLive, type LiveMessage } from './connection'
import { liveState, onLive, onLiveAgain, startLive, useLiveQueries } from '.'

class FakeSource {
  static CLOSED = 2
  static all: FakeSource[] = []
  static get last() {
    return FakeSource.all.at(-1)!
  }
  readyState = 0
  onopen?: () => void
  onmessage?: (message: { data: string }) => void
  onerror?: () => void
  constructor(public url: string) {
    FakeSource.all.push(this)
  }
  open() {
    this.readyState = 1
    this.onopen?.()
  }
  say(event: object) {
    this.onmessage?.({ data: JSON.stringify(event) })
  }
  fail(forGood: boolean) {
    this.readyState = forGood ? 2 : 0
    this.onerror?.()
  }
  close() {
    this.readyState = 2
  }
}

/** Locks of one browser: the next in line gets it when the holder's promise is done. */
class FakeLocks {
  private line = new Map<string, Promise<unknown>>()
  request(name: string, { signal }: { signal: AbortSignal }, work: () => Promise<void>): Promise<void> {
    const turn = (this.line.get(name) ?? Promise.resolve()).then(() => (signal.aborted ? undefined : work()))
    this.line.set(name, turn)
    return turn
  }
}

const changed = (what: string) => ({ kind: 'list.changed', what, id: null })
const settle = () => vi.advanceTimersByTimeAsync(0)
let messages: LiveMessage[]
const sink = (message: LiveMessage) => messages.push(message)
const events = (list = messages) => list.flatMap((m) => ('event' in m ? [m.event.kind] : []))

beforeEach(() => {
  vi.useFakeTimers()
  FakeSource.all = []
  messages = []
  vi.stubGlobal('EventSource', FakeSource)
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('one connection', () => {
  beforeEach(() => vi.stubGlobal('navigator', {}))

  it('passes on what the server says', () => {
    const connection = connectLive('w/1', 'u', sink)
    expect(FakeSource.last.url).toBe('/api/workspaces/w%2F1/live')
    FakeSource.last.open()
    FakeSource.last.say(changed('accounts'))
    expect(messages).toEqual([{ state: 'connecting' }, { state: 'open' }, { event: changed('accounts') }])
    connection.close()
    expect(FakeSource.last.readyState).toBe(2)
  })

  it('is not lost while the browser only opens the next stream', async () => {
    connectLive('w', 'u', sink)
    FakeSource.last.open()
    FakeSource.last.fail(false)
    await vi.advanceTimersByTimeAsync(1_000)
    FakeSource.last.open()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(FakeSource.all).toHaveLength(1)
    expect(messages).not.toContainEqual({ state: 'lost' })
    expect(events()).toEqual([])
  })

  it('tries again when it was refused, says so, and has the page ask again', async () => {
    connectLive('w', 'u', sink)
    FakeSource.last.open()
    FakeSource.last.fail(true)
    await vi.advanceTimersByTimeAsync(2_000)
    expect(FakeSource.all).toHaveLength(2)
    FakeSource.last.fail(true)
    await vi.advanceTimersByTimeAsync(3_000)
    expect(messages.at(-1)).toEqual({ state: 'lost' })
    expect(FakeSource.all).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(1_000)
    expect(FakeSource.all).toHaveLength(3)
    FakeSource.last.open()
    expect(messages.slice(-2)).toEqual([{ state: 'open' }, { event: { kind: 'live.again' } }])
  })

  it('begins where the channel was before the page had read anything', async () => {
    const answered = (position: string) =>
      positionMiddleware.onResponse!({ response: new Response(null, { headers: { [POSITION_HEADER]: position } }) } as never)
    await answered('ab.1')
    await vi.advanceTimersByTimeAsync(20_000)
    await answered('ab.7')
    await answered('ab.9')
    connectLive('w', 'u', sink)
    expect(FakeSource.last.url, 'the earliest of what the page shows').toBe('/api/workspaces/w/live?after=ab.7')
    await vi.advanceTimersByTimeAsync(3_000)
    FakeSource.last.open()
    expect(events(), 'the server tells what was missed').toEqual([])
    FakeSource.last.fail(true)
    await vi.advanceTimersByTimeAsync(2_000)
    expect(FakeSource.last.url, 'later the page asks for everything again').toBe('/api/workspaces/w/live')
  })

  it('has the page ask again when the first connection took long', async () => {
    connectLive('w', 'u', sink)
    await vi.advanceTimersByTimeAsync(3_000)
    FakeSource.last.open()
    expect(events()).toEqual(['live.again'])
  })
})

describe('the tabs of a browser', () => {
  let channels: Map<string, Set<{ onmessage?: (message: { data: unknown }) => void }>>

  beforeEach(() => {
    channels = new Map()
    vi.stubGlobal('navigator', { locks: new FakeLocks() })
    vi.stubGlobal(
      'BroadcastChannel',
      class {
        onmessage?: (message: { data: unknown }) => void
        constructor(private name: string) {
          channels.set(name, (channels.get(name) ?? new Set()).add(this))
        }
        postMessage(data: unknown) {
          for (const other of channels.get(this.name) ?? []) if (other !== this) other.onmessage?.({ data })
        }
        close() {
          channels.get(this.name)?.delete(this)
        }
      },
    )
  })

  it('share one connection, and another takes over', async () => {
    const second: LiveMessage[] = []
    const one = connectLive('w', 'u', sink)
    await settle()
    FakeSource.last.open()
    const two = connectLive('w', 'u', (m) => second.push(m))
    await settle()
    expect(FakeSource.all).toHaveLength(1)
    expect(second).toEqual([{ state: 'open' }])
    FakeSource.last.say(changed('pools'))
    expect(second.at(-1)).toEqual(messages.at(-1))

    one.close()
    await settle()
    expect(FakeSource.all).toHaveLength(2)
    FakeSource.last.open()
    expect(events(second)).toEqual(['list.changed', 'live.again'])
    two.close()
  })

  it('do not hear another person or workspace', async () => {
    connectLive('w', 'u1', sink)
    connectLive('w', 'u2', () => undefined)
    connectLive('w2', 'u1', () => undefined)
    await settle()
    expect(FakeSource.all).toHaveLength(3)
    FakeSource.all[1]!.say(changed('accounts'))
    FakeSource.all[2]!.say(changed('accounts'))
    expect(events()).toEqual([])
  })

  it('does not open one after it was closed while waiting', async () => {
    const one = connectLive('w', 'u', sink)
    await settle()
    const two = connectLive('w', 'u', sink)
    two.close()
    one.close()
    await settle()
    expect(FakeSource.all).toHaveLength(1)
  })
})

describe('what pages do with it', () => {
  let scope: EffectScope
  let stop: () => void

  beforeEach(() => {
    vi.stubGlobal('navigator', {})
    scope = effectScope()
    stop = startLive('w', 'u')
    FakeSource.last.open()
  })
  afterEach(() => {
    scope.stop()
    stop()
  })

  it('listens as long as it lives', () => {
    const heard: string[] = []
    scope.run(() => {
      onLive('list.changed', (event) => heard.push(event.what))
      onLiveAgain(() => heard.push('again'))
    })
    FakeSource.last.say(changed('accounts'))
    FakeSource.last.say({ kind: 'live.again' })
    FakeSource.last.say({ kind: 'something.newer' })
    scope.stop()
    FakeSource.last.say(changed('accounts'))
    expect(heard).toEqual(['accounts', 'again'])
    expect(liveState.value).toBe('open')
  })

  it('asks again once for many changes, and only for its own', async () => {
    const client = new QueryClient()
    const asked: unknown[] = []
    const ask = vi.spyOn(client, 'invalidateQueries').mockImplementation((filter) => {
      asked.push(typeof filter === 'object' ? filter.queryKey : undefined)
      return Promise.resolve()
    })
    const app = createApp({}).use(VueQueryPlugin, { queryClient: client })
    app.runWithContext(() => scope.run(() => useLiveQueries({ what: ['accounts'], keys: () => [['accounts', 'w'], ['pools', 'w']] })))
    FakeSource.last.say(changed('proxies'))
    await vi.advanceTimersByTimeAsync(500)
    expect(ask).not.toHaveBeenCalled()
    for (let i = 0; i < 50; i++) FakeSource.last.say(changed('accounts'))
    await vi.advanceTimersByTimeAsync(500)
    expect(asked).toEqual([['accounts', 'w'], ['pools', 'w']])
    FakeSource.last.say({ kind: 'live.again' })
    await vi.advanceTimersByTimeAsync(500)
    expect(ask).toHaveBeenCalledTimes(4)
  })
})
