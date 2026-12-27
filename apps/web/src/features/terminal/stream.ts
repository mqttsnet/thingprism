import { ApiError, toApiError } from '@/shared/api/client'
import type { Schemas } from '@/shared/api/client'

type ScreenEvent = Schemas['ScreenEvent']

/**
 * - `lost`: the connection broke, or that computer cannot be reached; it is tried again.
 * - `ended`: the program has ended.
 * - `refused`: it cannot be shown, and trying again would not help; `why` says so.
 */
export type ScreenState = 'connecting' | 'open' | 'lost' | 'ended' | 'refused'

export interface ScreenSink {
  /** Start with an empty terminal: everything there is to see comes next. */
  clear: () => void
  size: (cols: number, rows: number) => void
  output: (bytes: Uint8Array) => void
  state: (state: ScreenState, why?: ApiError) => void
}

const FIRST_WAIT = 1_000
const LONGEST_WAIT = 15_000
/** The server says something every twenty seconds, if only that it is still there. */
export const SILENT_MS = 50_000
/** That computer is not there right now. Everything else a person has to solve. */
const PASSES = new Set(['screen_not_reached', 'device_offline'])

const worthTrying = (error: unknown) => !(error instanceof ApiError) || error.status >= 500 || error.status === 429 || PASSES.has(error.code)

function bytesOf(base64: string): Uint8Array {
  const text = atob(base64)
  const bytes = new Uint8Array(text.length)
  for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i)
  return bytes
}

/**
 * The screen of a window as it comes from its computer. What comes through goes to `sink` and is kept
 * nowhere. Not an `EventSource`: that one cannot say why the server refused.
 */
export function watchScreen(url: string, sink: ScreenSink): { close: () => void } {
  const whole = new AbortController()
  let wait = FIRST_WAIT
  let over = false

  function take(event: ScreenEvent) {
    if (event.kind === 'clear') sink.clear()
    else if (event.kind === 'size' && event.cols && event.rows) sink.size(event.cols, event.rows)
    else if (event.kind === 'output' && event.data) sink.output(bytesOf(event.data))
    else if (event.kind === 'ended') over = true
  }

  /** One connection, until it ends. */
  async function connect(): Promise<void> {
    const one = new AbortController()
    const stop = () => one.abort()
    whole.signal.addEventListener('abort', stop)
    let silent = setTimeout(stop, SILENT_MS)
    try {
      const response = await fetch(url, { headers: { Accept: 'text/event-stream' }, credentials: 'same-origin', cache: 'no-store', signal: one.signal })
      if (!response.ok || !response.body) throw toApiError(response.status, await response.json().catch(() => undefined))
      sink.state('open')
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
      let rest = ''
      for (;;) {
        const { done, value } = await reader.read()
        if (done) return
        clearTimeout(silent)
        silent = setTimeout(stop, SILENT_MS)
        wait = FIRST_WAIT
        const lines = (rest + value).split('\n')
        rest = lines.pop() ?? ''
        for (const line of lines) if (line.startsWith('data: ')) take(JSON.parse(line.slice(6)) as ScreenEvent)
        if (over) return
      }
    } finally {
      clearTimeout(silent)
      whole.signal.removeEventListener('abort', stop)
      one.abort()
    }
  }

  async function run() {
    sink.state('connecting')
    while (!whole.signal.aborted) {
      let why: ApiError | undefined
      try {
        await connect()
      } catch (error) {
        if (whole.signal.aborted) return
        why = error instanceof ApiError ? error : undefined
        if (why?.code === 'window_not_running') over = true
        else if (!worthTrying(error)) return sink.state('refused', why)
      }
      if (whole.signal.aborted) return
      if (over) return sink.state('ended')
      sink.state('lost', why)
      await new Promise((resolve) => setTimeout(resolve, wait))
      wait = Math.min(wait * 2, LONGEST_WAIT)
    }
  }

  void run()
  return { close: () => whole.abort() }
}
