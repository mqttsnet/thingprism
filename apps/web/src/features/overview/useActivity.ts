import { useQuery } from '@tanstack/vue-query'
import { shallowRef, toValue, watch, type MaybeRefOrGetter } from 'vue'

import { timeZone } from '@/features/usage/api'
import { api, unwrap } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { useIntervalFn } from '@/shared/lib/useIntervalFn'
import { onLive, onLiveAgain, type LiveEvent, type LiveKind } from '@/shared/live'

import { nowOf, withAccount, withAnswer, withSource, type Now } from './activity'

/** As long as nothing is heard, the server is asked again this often: an event can be missed. */
const ASK_AGAIN_MS = 30_000
const KINDS = ['activity.source', 'activity.request', 'activity.first_output', 'activity.rerouted', 'activity.answer', 'activity.switched'] as const
export type ActivityEvent = Extract<LiveEvent, { kind: (typeof KINDS)[number] }>

/** What is going on in this workspace, kept up to date by its events; `tell` hears each of them too. */
export function useActivity(tell: (event: ActivityEvent) => void, wanted: MaybeRefOrGetter<boolean> = true) {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: ['activity', workspaceId],
    queryFn: () =>
      unwrap(api.GET('/api/workspaces/{workspace_id}/activity', { params: { ...inWorkspace(workspaceId.value), query: { tz: timeZone() } } })),
    refetchOnMount: 'always',
    enabled: () => toValue(wanted),
  })

  const now = shallowRef<Now | null>(null)
  watch(
    () => query.data.value,
    (data) => (now.value = data ? nowOf(data, Date.now()) : null),
    { immediate: true },
  )

  let heard = Date.now()
  function take(event: ActivityEvent) {
    heard = Date.now()
    if (now.value) now.value = applied(now.value, event, heard)
    tell(event)
  }
  for (const kind of KINDS) onLive(kind as LiveKind, (event) => take(event as ActivityEvent))
  // `refetch` asks even for what is not wanted.
  onLiveAgain(() => void (toValue(wanted) && query.refetch()))
  useIntervalFn(() => {
    if (toValue(wanted) && Date.now() - heard >= ASK_AGAIN_MS) void query.refetch()
  }, ASK_AGAIN_MS)

  return { ...query, now }
}

function applied(now: Now, event: ActivityEvent, at: number): Now {
  switch (event.kind) {
    case 'activity.source':
      return withSource(now, event.source)
    case 'activity.answer':
      return withAnswer(now, { at, source: event.source_id, account: event.account_id, tokens: event.tokens?.total ?? 0, count: event.answers ?? 1 })
    case 'activity.request':
      return withAccount(now, event.source_id, event.account_id)
    case 'activity.rerouted':
    case 'activity.switched':
      return withAccount(now, event.source_id, event.to_account_id)
    default:
      return now
  }
}
