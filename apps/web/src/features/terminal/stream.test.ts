import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SILENT_MS, watchScreen, type ScreenState } from './stream'

/** A server whose answers the test writes piece by piece. */
function served() {
  const connections: { say: (event: object) => void; raw: (text: string) => void; end: () => void; signal: AbortSignal }[] = []
  const answers: (() => Response)[] = []
  const fetched = vi.fn((_url: string, init: RequestInit) => {
    const refusal = answers.shift()
    if (refusal) return Promise.resolve(refusal())
    const signal = init.signal as AbortSignal
    const body = new ReadableStream<Uint8Array>({
      start(to) {
        const raw = (text: string) => to.enqueue(new TextEncoder().encode(text))
        connections.push({ raw, say: (event) => raw(`data: ${JSON.stringify(event)}\n\n`), end: () => to.close(), signal })
        signal.addEventListener('abort', () => to.error(new DOMException('gone', 'AbortError')))
      },
    })
    return Promise.resolve(new Response(body, { status: 200 }))
  })
  vi.stubGlobal('fetch', fetched)
  return { connections, answers, fetched }
}

const refusal = (status: number, code: string) => () => Response.json({ error: { code, message: code } }, { status })

function seen() {
  const states: ScreenState[] = []
  const log: string[] = []
  const decoder = new TextDecoder()
  return {
    states,
    log,
    sink: {
      clear: () => void log.push('clear'),
      size: (cols: number, rows: number) => void log.push(`${cols}x${rows}`),
      output: (bytes: Uint8Array) => void log.push(decoder.decode(bytes, { stream: true })),
      state: (state: ScreenState) => void states.push(state),
    },
  }
}

const soon = () => vi.advanceTimersByTimeAsync(5)
const base64 = (bytes: Uint8Array) => btoa(String.fromCharCode(...bytes))

beforeEach(() => void vi.useFakeTimers())
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('the screen of a window', () => {
  it('passes on size, a clean start and what is written, also when a letter comes in two parts', async () => {
    const server = served()
    const { sink, log, states } = seen()
    const watching = watchScreen('/screen', sink)
    await soon()
    const letter = new TextEncoder().encode('好')
    server.connections[0]!.raw('retry: 1000\ndata: {"kind":"size","cols":90,')
    server.connections[0]!.raw('"rows":30}\n\n')
    server.connections[0]!.say({ kind: 'clear' })
    server.connections[0]!.say({ kind: 'output', data: base64(letter.slice(0, 1)) })
    server.connections[0]!.say({ kind: 'output', data: '' })
    server.connections[0]!.say({ kind: 'output', data: base64(letter.slice(1)) })
    await soon()
    expect(log.filter(Boolean)).toEqual(['90x30', 'clear', '好'])
    expect(states).toEqual(['connecting', 'open'])
    watching.close()
  })

  it('comes back after a lost connection, later and later, and not once it is closed', async () => {
    const server = served()
    const { sink, states } = seen()
    const watching = watchScreen('/screen', sink)
    await soon()
    server.connections[0]!.end()
    server.answers.push(refusal(409, 'screen_not_reached'), refusal(502, 'http_502'))
    await soon()
    expect(states.at(-1)).toBe('lost')
    await vi.advanceTimersByTimeAsync(1_000)
    expect(server.fetched).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(2_000)
    expect(server.fetched).toHaveBeenCalledTimes(3)
    await vi.advanceTimersByTimeAsync(3_900)
    expect(server.fetched).toHaveBeenCalledTimes(3)
    await vi.advanceTimersByTimeAsync(200)
    expect(states.at(-1)).toBe('open')
    watching.close()
    expect(server.connections.at(-1)!.signal.aborted).toBe(true)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(server.fetched).toHaveBeenCalledTimes(4)
    expect(states.at(-1)).toBe('open')
  })

  it('takes a connection that says nothing for a lost one', async () => {
    const server = served()
    const { sink, states } = seen()
    const watching = watchScreen('/screen', sink)
    await vi.advanceTimersByTimeAsync(SILENT_MS + 10)
    expect(states.at(-1)).toBe('lost')
    watching.close()
    expect(server.fetched).toHaveBeenCalledTimes(1)
  })

  it('ends with the program, and does not ask again where a person has to help', async () => {
    const server = served()
    const first = seen()
    watchScreen('/screen', first.sink)
    await soon()
    server.connections[0]!.say({ kind: 'ended' })
    await soon()
    server.answers.push(refusal(409, 'window_not_running'))
    const second = seen()
    watchScreen('/screen', second.sink)
    server.answers.push(refusal(409, 'no_screen'))
    const third = seen()
    watchScreen('/screen', third.sink)
    await vi.advanceTimersByTimeAsync(60_000)
    expect([first, second, third].map((s) => s.states.at(-1))).toEqual(['ended', 'ended', 'refused'])
    expect(server.fetched).toHaveBeenCalledTimes(3)
  })
})
