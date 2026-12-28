import { useQuery, useQueryClient } from '@tanstack/vue-query'
import type { MaybeRefOrGetter } from 'vue'
import { computed, toValue } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { useLiveQueries } from '@/shared/live'

/** What every web page of an account is opened with, and what a check saw of it. */
export type Environment = Schemas['EnvironmentOut']
export type EnvironmentUpdate = Partial<Schemas['EnvironmentUpdate']>
export type EnvironmentCheck = Schemas['EnvironmentCheck']

const KEY = 'environment'
const PATH = '/api/workspaces/{workspace_id}/accounts/{account_id}/environment'

export function useEnvironment(accountId: MaybeRefOrGetter<string>, wanted: MaybeRefOrGetter<boolean> = true) {
  const workspaceId = useWorkspaceId()
  const id = computed(() => toValue(accountId))
  const query = useQuery({
    queryKey: [KEY, workspaceId, id],
    queryFn: () => unwrap(api.GET(PATH, { params: inWorkspace(workspaceId.value, { account_id: id.value }) })),
    enabled: computed(() => toValue(wanted)),
  })
  // Time zone, language and proxy are changed in other places too.
  useLiveQueries({ what: ['environments', 'accounts', 'proxies'], keys: () => [[KEY, workspaceId.value]] })
  return query
}

export function useEnvironmentApi(accountId: MaybeRefOrGetter<string>) {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const at = () => ({ params: inWorkspace(workspaceId.value, { account_id: toValue(accountId) }) })

  async function keep(work: Promise<Environment>): Promise<Environment> {
    const id = toValue(accountId)
    const found = await work
    client.setQueryData([KEY, workspaceId.value, id], found)
    return found
  }

  return {
    update: (body: EnvironmentUpdate) => keep(unwrap(api.PATCH(PATH, { ...at(), body: body as Schemas['EnvironmentUpdate'] }))),
    /** Starts a look; the result comes with the next answer. */
    check: () => keep(unwrap(api.POST(`${PATH}/check`, { ...at(), body: {} }))),
    acceptExit: () => keep(unwrap(api.POST(`${PATH}/accept-exit`, at()))),
  }
}
