import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { rememberById } from '@/shared/lib/remember'

export type Pool = Schemas['PoolOut']
export type PoolMember = Schemas['PoolMember']
export type PoolMemberIn = Schemas['PoolMemberIn']
export type PoolSettings = Schemas['PoolSettings']
export type PoolEvent = Schemas['PoolEventOut']
export type Strategy = Pool['strategy']

/** Who is in use changes with every window that opens, so pools are looked at more often. */
const REFRESH_MS = 15_000

export function fetchPools(workspaceId: string) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/pools', { params: inWorkspace(workspaceId) }))
}

const poolsById = rememberById<Pool>()

export function usePools() {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: ['pools', workspaceId],
    queryFn: () => fetchPools(workspaceId.value),
    refetchInterval: REFRESH_MS,
  })
  const byId = computed(() => poolsById(query.data.value))
  return { ...query, byId }
}

export function usePoolEvents(poolId: Readonly<Ref<string | undefined>>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['pool-events', workspaceId, poolId],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/pools/{pool_id}/events', {
          params: inWorkspace(workspaceId.value, { pool_id: poolId.value! }),
        }),
      ),
    enabled: computed(() => !!poolId.value),
  })
}

export function usePoolApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const at = (poolId: string) => ({ params: inWorkspace(workspaceId.value, { pool_id: poolId }) })
  const listKey = () => ['pools', workspaceId.value]

  function changed() {
    for (const key of ['pools', 'pool-events', 'accounts', 'instances']) void client.invalidateQueries({ queryKey: [key] })
  }

  /** Show the pool the server answered with at once, then look at everything it touches. */
  async function after(work: Promise<Pool>): Promise<Pool> {
    try {
      const pool = await work
      client.setQueryData<Pool[]>(listKey(), (list) =>
        list?.some((p) => p.id === pool.id) ? list.map((p) => (p.id === pool.id ? pool : p)) : [...(list ?? []), pool],
      )
      return pool
    } finally {
      changed()
    }
  }

  return {
    create: (body: Schemas['PoolCreate']) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/pools', { params: inWorkspace(workspaceId.value), body }))),
    update: (id: string, body: PoolSettings) => {
      // Sliders and switches answer the hand at once; a refusal brings the old value back.
      client.setQueryData<Pool[]>(listKey(), (list) => list?.map((p) => (p.id === id ? ({ ...p, ...body } as Pool) : p)))
      return after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/pools/{pool_id}', { ...at(id), body })))
    },
    remove: async (id: string) => {
      await unwrap(api.DELETE('/api/workspaces/{workspace_id}/pools/{pool_id}', at(id)))
      client.setQueryData<Pool[]>(listKey(), (list) => list?.filter((p) => p.id !== id))
      changed()
    },
    setMembers: (id: string, body: PoolMemberIn[]) =>
      after(unwrap(api.PUT('/api/workspaces/{workspace_id}/pools/{pool_id}/members', { ...at(id), body }))),
    pin: (id: string, accountId: string | null) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/pools/{pool_id}/pin', { ...at(id), body: { account_id: accountId } }))),
    answerSuggestion: (id: string, accept: boolean) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/pools/{pool_id}/suggestion', { ...at(id), body: { accept } }))),
    revert: (id: string, eventId: string) =>
      after(
        unwrap(
          api.POST('/api/workspaces/{workspace_id}/pools/{pool_id}/events/{event_id}/revert', {
            params: inWorkspace(workspaceId.value, { pool_id: id, event_id: eventId }),
          }),
        ),
      ),
    /** Take a pool out of the list without telling the server yet; answers how to put it back. */
    hide: (id: string) => {
      const before = client.getQueryData<Pool[]>(listKey())
      void client.cancelQueries({ queryKey: listKey() })
      client.setQueryData<Pool[]>(listKey(), (list) => list?.filter((p) => p.id !== id))
      return () => client.setQueryData(listKey(), before)
    },
    /** Show an order the user just made before the server has answered. */
    preview: (id: string, members: PoolMember[]) =>
      client.setQueryData<Pool[]>(listKey(), (list) => list?.map((p) => (p.id === id ? { ...p, members } : p))),
  }
}
