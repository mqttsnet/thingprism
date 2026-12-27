import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'

import { api, unwrap } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

import { bindingFrom, bindingKey } from './bindings'

/** While somebody types a path the server is not asked for each letter. */
const PAUSE_MS = 350

/** The account or pool a folder was last opened with, as the computer it is on remembers it. */
export function useFolderAccount(at: Readonly<Ref<{ deviceId: string; path: string; provider: string } | null>>) {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()

  const settled = ref(at.value)
  let timer: ReturnType<typeof setTimeout> | undefined
  watch(at, (next) => {
    clearTimeout(timer)
    timer = setTimeout(() => (settled.value = next), PAUSE_MS)
  })
  onScopeDispose(() => clearTimeout(timer))

  const key = computed(() => ['folder-account', workspaceId.value, settled.value])
  const params = () => ({
    params: { ...inWorkspace(workspaceId.value), query: { device_id: settled.value!.deviceId, path: settled.value!.path, provider: settled.value!.provider } },
  })
  const query = useQuery({
    queryKey: key,
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/instances/defaults', params())),
    enabled: computed(() => settled.value !== null),
    // A folder nobody can read yet has no account; that is no fault worth telling.
    retry: false,
    gcTime: 0,
  })

  /** As one string for a select; empty when the folder has none. */
  const remembered = computed(() => {
    const found = settled.value ? query.data.value : null
    if (!found) return ''
    return bindingKey(bindingFrom(found.pool_id ? `pool:${found.pool_id}` : `account:${found.account_id ?? ''}`))
  })

  async function forget(): Promise<void> {
    await unwrap(api.DELETE('/api/workspaces/{workspace_id}/instances/defaults', params()))
    client.setQueryData(key.value, null)
  }

  return { remembered, forget }
}
