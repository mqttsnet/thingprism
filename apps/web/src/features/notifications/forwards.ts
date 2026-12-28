import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace } from '@/shared/api/workspace'
import { hasText, t } from '@/shared/i18n/text'

export type ForwardTarget = Schemas['ForwardTargetOut']
export type ForwardPlace = ForwardTarget['place']
export type ForwardTargetIn = Schemas['ForwardTargetIn']

export const PLACES: readonly ForwardPlace[] = ['wecom', 'feishu', 'dingtalk', 'bark', 'ntfy', 'webhook']
/** Those that can check who sends, or want a token. */
export const WITH_SECRET: ReadonlySet<ForwardPlace> = new Set<ForwardPlace>(['feishu', 'dingtalk', 'ntfy', 'webhook'])

export const placeName = (place: ForwardPlace) => t(`notifications.forward.places.${place}`)
/** A text of one service, or the one for all of them. */
export function placeText(place: ForwardPlace, what: 'address' | 'addressHint' | 'secret'): string {
  const own = `notifications.forward.${what}.${place}`
  return t(hasText(own) ? own : `notifications.forward.${what}.other`)
}

/** Where a member's notifications go when nobody is at the computer. Everybody has their own. */
export function useForwards(workspaceId: Readonly<Ref<string>>) {
  const client = useQueryClient()
  const key = computed(() => ['forwards', workspaceId.value])
  const query = useQuery({
    queryKey: key,
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/forwards', { params: inWorkspace(workspaceId.value) })),
  })
  const at = (id: string) => ({ params: inWorkspace(workspaceId.value, { target_id: id }) })

  /** The server answers with the place as it is now. */
  async function after(work: Promise<ForwardTarget>): Promise<ForwardTarget> {
    const place = await work
    client.setQueryData<ForwardTarget[]>(key.value, (list = []) =>
      list.some((p) => p.id === place.id) ? list.map((p) => (p.id === place.id ? place : p)) : [...list, place],
    )
    return place
  }

  return {
    ...query,
    places: computed(() => query.data.value ?? []),
    /** Sends a first message; an address that does not work is not kept. */
    add: (body: ForwardTargetIn) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/forwards', { params: inWorkspace(workspaceId.value), body }))),
    change: (id: string, body: Schemas['ForwardTargetUpdate']) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/forwards/{target_id}', { ...at(id), body }))),
    test: (id: string) => after(unwrap(api.POST('/api/workspaces/{workspace_id}/forwards/{target_id}/test', at(id)))),
    async remove(id: string) {
      await unwrap(api.DELETE('/api/workspaces/{workspace_id}/forwards/{target_id}', at(id)))
      client.setQueryData<ForwardTarget[]>(key.value, (list = []) => list.filter((p) => p.id !== id))
    },
  }
}
