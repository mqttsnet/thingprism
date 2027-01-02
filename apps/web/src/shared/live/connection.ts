import type { operations } from '@/shared/api/generated/schema'
import { livePosition } from '@/shared/api/livePosition'

/** What just happened in the workspace, as the server says it (`core/live.py`). */
export type LiveEvent = operations['streamLive']['responses'][200]['content']['application/json']
export type LiveKind = LiveEvent['kind']
export type LiveOf<K extends LiveKind> = Extract<LiveEvent, { kind: K }>
/** `lost`: nothing has come through for a while, so what the page shows may be old. */
export type LiveState = 'connecting' | 'open' | 'lost'

export type LiveMessage = { event: LiveEvent } | { state: LiveState }
type Sink = (message: LiveMessage) => void
interface Closable {
  close: () => void
}

const AGAIN: LiveMessage = { event: { kind: 'live.again' } }
/** The stream ends every minute and the browser opens the next one: only a longer gap is a loss. */
const LOST_AFTER = 5_000
const FIRST_WAIT = 2_000
const LONGEST_WAIT = 60_000

/**
 * The connection of one workspace. The tabs of a browser share one, because a browser opens only six
 * connections to a server at a time: the first tab holds it and passes on what it hears; when it is
 * closed, another takes over. Where the browser has no locks (plain HTTP on another computer), each tab
 * has its own.
 */
export function connectLive(workspaceId: string, userId: string, sink: Sink): Closable {
  const url = `/api/workspaces/${encodeURIComponent(workspaceId)}/live`
  if (!globalThis.navigator?.locks || !globalThis.BroadcastChannel) return open(url, sink)

  const name = `thingprism-live-${workspaceId}-${userId}`
  const others = new BroadcastChannel(name)
  const waiting = new AbortController()
  let state: LiveState = 'connecting'
  let own: Closable | undefined
  let release: (() => void) | undefined
  let heard = false

  others.onmessage = ({ data }: MessageEvent<LiveMessage | 'state?'>) => {
    if (data !== 'state?') {
      heard = true
      sink(data)
    } else if (own) {
      others.postMessage({ state } satisfies LiveMessage)
    }
  }
  others.postMessage('state?')

  navigator.locks
    .request(name, { signal: waiting.signal }, () => {
      own = open(
        url,
        (message) => {
          if ('state' in message) state = message.state
          sink(message)
          others.postMessage(message)
        },
        // Another tab was listening until now: what happened in between reached nobody.
        heard,
      )
      return new Promise<void>((resolve) => (release = resolve))
    })
    .catch(() => undefined) // given up before it was our turn

  return {
    close() {
      waiting.abort()
      own?.close()
      others.close()
      release?.()
    },
  }
}

function open(url: string, sink: Sink, missed = false): Closable {
  let source: EventSource | undefined
  let retry: ReturnType<typeof setTimeout> | undefined
  let gap: ReturnType<typeof setTimeout> | undefined
  let wait = FIRST_WAIT
  const started = Date.now()
  /** The page asked for its data before this is open. What changed since is told from there on. */
  const after = missed ? undefined : livePosition()
  let first = true

  const connect = () => {
    source = new EventSource(first && after ? `${url}?after=${encodeURIComponent(after)}` : url)
    source.onopen = () => {
      clearTimeout(gap)
      gap = undefined
      wait = FIRST_WAIT
      sink({ state: 'open' })
      // Without knowing where to begin: what the page asked for when it was opened may already be old.
      if (missed || (first && !after && Date.now() - started > FIRST_WAIT)) sink(AGAIN)
      missed = first = false
    }
    source.onmessage = (message: MessageEvent<string>) => sink({ event: JSON.parse(message.data) as LiveEvent })
    source.onerror = () => {
      gap ??= setTimeout(() => sink({ state: 'lost' }), LOST_AFTER)
      if (source?.readyState !== EventSource.CLOSED) return // the browser goes on by itself, where it was
      missed = true
      retry = setTimeout(connect, wait)
      wait = Math.min(wait * 2, LONGEST_WAIT)
    }
  }
  sink({ state: 'connecting' })
  connect()

  return {
    close() {
      clearTimeout(retry)
      clearTimeout(gap)
      source?.close()
    },
  }
}
