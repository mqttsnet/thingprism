import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

import { isBusy } from './state'

export type Instance = Schemas['InstanceOut']
export type InstanceCreate = Schemas['InstanceCreate']
export type InstanceUpdate = Schemas['InstanceUpdate']
export type Conversation = Schemas['ConversationOut']
export type ConversationMove = Schemas['ConversationMoveOut']

const REFRESH_MS = 10_000
/** While one is starting, stopping or switching. */
const BUSY_MS = 1_500

export function fetchInstances(workspaceId: string) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/instances', { params: inWorkspace(workspaceId) }))
}

export function useInstances() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['instances', workspaceId],
    queryFn: () => fetchInstances(workspaceId.value),
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? BUSY_MS : REFRESH_MS),
  })
}

/** What is looked for in 历史, and how many of them are shown. Nothing given: the newest. */
export interface ConversationSearch {
  q?: string
  provider?: string
  device_id?: string
  limit?: number
}

export function useConversations(enabled: MaybeRefOrGetter<boolean> = true, search: MaybeRefOrGetter<ConversationSearch> = {}) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['conversations', workspaceId, computed(() => toValue(search))],
    queryFn: () =>
      unwrap(api.GET('/api/workspaces/{workspace_id}/conversations', { params: { ...inWorkspace(workspaceId.value), query: toValue(search) } })),
    enabled: () => toValue(enabled),
    // The list stays while the next letter is looked for.
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.some((c) => c.move?.state === 'running') ? BUSY_MS : false),
  })
}

export function useInstanceApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const at = (id: string) => ({ params: inWorkspace(workspaceId.value, { instance_id: id }) })
  const here = () => ({ params: inWorkspace(workspaceId.value) })
  const listKey = () => ['instances', workspaceId.value]

  function changed() {
    for (const key of ['instances', 'pools', 'accounts']) void client.invalidateQueries({ queryKey: [key] })
  }

  async function after(work: Promise<Instance>): Promise<Instance> {
    const instance = await work
    client.setQueryData<Instance[]>(listKey(), (list) =>
      list?.some((i) => i.id === instance.id) ? list.map((i) => (i.id === instance.id ? instance : i)) : [instance, ...(list ?? [])],
    )
    changed()
    return instance
  }

  return {
    create: (body: InstanceCreate) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/instances', { ...here(), body }))),
    update: (id: string, body: InstanceUpdate) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/instances/{instance_id}', { ...at(id), body }))),
    start: (id: string) => after(unwrap(api.POST('/api/workspaces/{workspace_id}/instances/{instance_id}/start', at(id)))),
    stop: (id: string) => after(unwrap(api.POST('/api/workspaces/{workspace_id}/instances/{instance_id}/stop', at(id)))),
    /** Move a temporary folder to one that stays. */
    keep: (id: string, path: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/instances/{instance_id}/keep', { ...at(id), body: { path } }))),
    focus: (id: string) => unwrap(api.POST('/api/workspaces/{workspace_id}/instances/{instance_id}/focus', at(id))),
    duplicate: (id: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/instances/{instance_id}/duplicate', at(id)))),
    switchTo: (id: string, body: Schemas['SwitchIn']) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/instances/{instance_id}/switch', { ...at(id), body }))),
    stopAll: async () => {
      await unwrap(api.POST('/api/workspaces/{workspace_id}/instances/stop-all', here()))
      changed()
    },
    remove: async (id: string) => {
      await unwrap(api.DELETE('/api/workspaces/{workspace_id}/instances/{instance_id}', at(id)))
      changed()
    },
    resume: (conversationId: string) =>
      after(
        unwrap(
          api.POST('/api/workspaces/{workspace_id}/conversations/{conversation_id}/resume', {
            params: inWorkspace(workspaceId.value, { conversation_id: conversationId }),
            body: {},
          }),
        ),
      ),
    /** Go on with it on another computer. It is only begun: `move` of the conversation says how it goes. */
    move: async (conversationId: string, body: Schemas['MoveIn']): Promise<ConversationMove> => {
      const move = await unwrap(
        api.POST('/api/workspaces/{workspace_id}/conversations/{conversation_id}/move', {
          params: inWorkspace(workspaceId.value, { conversation_id: conversationId }),
          body,
        }),
      )
      const key = ['conversations', workspaceId.value]
      client.setQueriesData<Conversation[]>({ queryKey: key }, (list) => list?.map((c) => (c.id === conversationId ? { ...c, move } : c)))
      void client.invalidateQueries({ queryKey: key })
      return move
    },
    /** Take one off the list until it can no longer be taken back; answers how to put it back. */
    hide: (id: string) => {
      const before = client.getQueryData<Instance[]>(listKey())
      void client.cancelQueries({ queryKey: listKey() })
      client.setQueryData<Instance[]>(listKey(), (list) => list?.filter((i) => i.id !== id))
      return () => client.setQueryData(listKey(), before)
    },
  }
}
