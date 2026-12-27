import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { reasonText } from '@/shared/i18n/reasons'
import { durationText } from '@/shared/lib/time'

export type Todo = Schemas['TodoOut']

/** Areas whose changes can open a matter or settle one. */
export const TODO_AREAS = ['notifications', 'instances', 'pools', 'proxies', 'accounts', 'devices'] as const

/** Changes come through the live channel (./components/NotificationRelay.vue); this is the net below it. */
const AGAIN_MS = 60_000

/**
 * What waits for this person: windows for their approval, accounts to sign in again. The server works
 * it out anew at every look, so an entry leaves by itself once the matter is settled.
 * It goes on in the background: the number on the app's icon is this one.
 */
export function useTodo(workspaceId: MaybeRefOrGetter<string>) {
  const query = useQuery({
    queryKey: computed(() => ['todo', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/todo', { params: inWorkspace(toValue(workspaceId)) })),
    refetchInterval: AGAIN_MS,
    refetchIntervalInBackground: true,
    refetchOnWindowFocus: true,
  })
  const items = computed(() => query.data.value ?? [])
  return { ...query, items, count: computed(() => items.value.length) }
}

/** What an entry is about when no tool or site stands for it. */
export const TODO_ICONS: Record<Todo['kind'], string> = {
  waiting: 'run',
  switch: 'swap',
  proxy: 'globe',
  sign_in: 'key',
  moved: 'laptop',
  expiring: 'clock',
}

/** The second line: facts beside each other, each in the reader's language. */
export function todoDetail(item: Todo, toolName: string, now: Date): string {
  const waited = item.kind === 'waiting' && item.since ? t('notifications.todo.waited', { time: durationText(item.since, now) }) : ''
  return [toolName, item.detail ? reasonText(item.detail) : '', waited].filter(Boolean).join(' · ')
}
