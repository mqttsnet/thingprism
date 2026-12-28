import { useQueryClient, type QueryKey } from '@tanstack/vue-query'
import { onScopeDispose, readonly, ref } from 'vue'

import { connectLive, type LiveEvent, type LiveKind, type LiveOf, type LiveState } from './connection'

export type { LiveEvent, LiveKind, LiveOf, LiveState } from './connection'

/**
 * What appears without reloading.
 *
 *     onLive('window.state', (event) => …)            // do something with it
 *     useLiveQueries({ what: ['accounts'], keys: [['accounts', workspaceId]] })   // ask again
 *
 * An event is a hint: it can be missed, and then `live.again` comes. `useLiveQueries` takes care of that;
 * whoever keeps something of their own listens with `onLiveAgain`.
 */
const state = ref<LiveState | 'off'>('off')
export const liveState = readonly(state)

type Handler = (event: LiveEvent) => void
const handlers = new Map<LiveKind, Set<Handler>>()

function hear(event: LiveEvent): void {
  for (const handler of [...(handlers.get(event.kind) ?? [])]) handler(event)
}

/** Listens as long as the component (or effect scope) lives. */
export function onLive<K extends LiveKind>(kind: K, handler: (event: LiveOf<K>) => void): void {
  const known = handlers.get(kind) ?? new Set<Handler>()
  handlers.set(kind, known.add(handler as Handler))
  onScopeDispose(() => known.delete(handler as Handler))
}

/** Something may have been missed: ask for what you show once more. */
export function onLiveAgain(handler: () => void): void {
  onLive('live.again', handler)
}

interface QueryRule {
  /** Areas of `list.changed`. */
  what?: readonly string[]
  /** Other kinds after which the answer is different. */
  on?: readonly LiveKind[]
  /** The queries to ask again; the beginning of a key is enough. */
  keys: readonly QueryKey[] | (() => readonly QueryKey[])
}

/** Many changes at once (an import of fifty accounts) are asked for once. */
const TOGETHER = 200

export function useLiveQueries(rule: QueryRule): void {
  const client = useQueryClient()
  let timer: ReturnType<typeof setTimeout> | undefined
  const ask = () => {
    timer ??= setTimeout(() => {
      timer = undefined
      const keys = typeof rule.keys === 'function' ? rule.keys() : rule.keys
      for (const queryKey of keys) void client.invalidateQueries({ queryKey })
    }, TOGETHER)
  }
  onLive('list.changed', (event) => {
    if (rule.what?.includes(event.what)) ask()
  })
  for (const kind of rule.on ?? []) onLive(kind, ask)
  onLiveAgain(ask)
  onScopeDispose(() => clearTimeout(timer))
}

/** The shell opens the connection (`features/live`); pages only listen. */
export function startLive(workspaceId: string, userId: string): () => void {
  const connection = connectLive(workspaceId, userId, (message) => {
    if ('event' in message) hear(message.event)
    else state.value = message.state
  })
  return () => {
    connection.close()
    state.value = 'off'
  }
}
