import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api, ApiError, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

export type Sync = Schemas['SyncOut']
export type SyncQuestion = Schemas['SyncQuestion']
export type SyncConflict = Schemas['SyncConflict']
export type SyncComputer = Schemas['SyncComputerOut']
export type SyncLook = Schemas['SyncLook']
export type Vault = Schemas['VaultOut']

const LOOK_MS = 5_000

/** This computer's side. `isServer`: this is no computer of anybody's; it only keeps the lists of others. */
export function useSync() {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: computed(() => ['sync', workspaceId.value]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/sync', { params: inWorkspace(workspaceId.value) })),
    retry: false,
    refetchInterval: (q) => (q.state.data && q.state.data.state !== 'off' ? LOOK_MS : false),
  })
  const refused = computed(() => (query.error.value instanceof ApiError ? query.error.value : null))
  return { ...query, isServer: computed(() => refused.value?.code === 'sync_is_server'), notOwner: computed(() => refused.value?.status === 403) }
}

/** What the server keeps for whoever is signed in there. */
export const useVault = (enabled: () => boolean) =>
  useQuery({ queryKey: ['vault'], queryFn: () => unwrap(api.GET('/api/vault')), enabled: computed(enabled), refetchInterval: 20_000 })

export function useVaultApi() {
  const client = useQueryClient()
  return {
    link: () => unwrap(api.POST('/api/vault/links')),
    erase: async () => {
      await unwrap(api.DELETE('/api/vault'))
      await client.invalidateQueries({ queryKey: ['vault'] })
    },
  }
}

export function useSyncApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const at = () => ({ params: inWorkspace(workspaceId.value) })

  /** Most answers are the page as it is afterwards. */
  async function shown(work: Promise<Sync>): Promise<Sync> {
    const now = await work
    client.setQueryData(['sync', workspaceId.value], now)
    // The list itself may have changed as well.
    for (const key of ['accounts', 'pools', 'proxies', 'todo']) void client.invalidateQueries({ queryKey: [key] })
    return now
  }

  return {
    look: (link: string) => unwrap(api.POST('/api/workspaces/{workspace_id}/sync/look', { ...at(), body: { link } })),
    start: async (link: string) => {
      const started = await unwrap(api.POST('/api/workspaces/{workspace_id}/sync/start', { ...at(), body: { link } }))
      await shown(Promise.resolve(started.sync))
      return started.recovery_code ?? null
    },
    enterCode: (code: string) => shown(unwrap(api.POST('/api/workspaces/{workspace_id}/sync/code', { ...at(), body: { code } }))),
    begin: () => shown(unwrap(api.POST('/api/workspaces/{workspace_id}/sync/begin', at()))),
    now: () => shown(unwrap(api.POST('/api/workspaces/{workspace_id}/sync/now', at()))),
    invite: (my_password: string) => unwrap(api.POST('/api/workspaces/{workspace_id}/sync/invitations', { ...at(), body: { my_password } })),
    invitation: (id: string) =>
      unwrap(api.GET('/api/workspaces/{workspace_id}/sync/invitations/{invitation_id}', { params: inWorkspace(workspaceId.value, { invitation_id: id }) })),
    remove: (id: string) =>
      shown(unwrap(api.DELETE('/api/workspaces/{workspace_id}/sync/computers/{computer_id}', { params: inWorkspace(workspaceId.value, { computer_id: id }) }))),
    setSecrets: (on: boolean, my_password: string) =>
      shown(unwrap(api.PUT('/api/workspaces/{workspace_id}/sync/secrets', { ...at(), body: { on, my_password } }))),
    newRecoveryCode: async (my_password: string) => {
      const { recovery_code } = await unwrap(api.POST('/api/workspaces/{workspace_id}/sync/recovery', { ...at(), body: { my_password } }))
      void client.invalidateQueries({ queryKey: ['sync'] })
      return recovery_code
    },
    recoverySaved: () => shown(unwrap(api.POST('/api/workspaces/{workspace_id}/sync/recovery/saved', at()))),
    answer: (ids: string[], keep: boolean) => shown(unwrap(api.POST('/api/workspaces/{workspace_id}/sync/answers', { ...at(), body: { ids, keep } }))),
    choose: (conflict: SyncConflict, other: boolean) =>
      shown(unwrap(api.POST('/api/workspaces/{workspace_id}/sync/choices', { ...at(), body: { id: conflict.id, field: conflict.field, other } }))),
    stop: async (erase: boolean) => {
      const left = await unwrap(api.DELETE('/api/workspaces/{workspace_id}/sync', { params: { ...at().params, query: { erase } } }))
      await client.invalidateQueries({ queryKey: ['sync'] })
      return left.server_told
    },
  }
}
