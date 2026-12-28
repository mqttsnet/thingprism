import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { rememberById } from '@/shared/lib/remember'

export type Proxy = Schemas['ProxyOut']
export type ProxyExit = Schemas['ProxyExit']
export type ProxyUpdate = Schemas['ProxyUpdate']
export type ProxyQuality = Schemas['ProxyQuality']
export type ProxySettings = Schemas['ProxySettingsIO']
export type ProxyIn = Schemas['ProxyIn']
export type QualitySource = Schemas['QualitySourceOut']

const REFRESH_MS = 30_000
/** While the first check of a new proxy is still running. */
const CHECKING_MS = 3_000

export function fetchProxies(workspaceId: string) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/proxies', { params: inWorkspace(workspaceId) }))
}

const proxiesById = rememberById<Proxy>()

export function useProxies() {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: ['proxies', workspaceId],
    queryFn: () => fetchProxies(workspaceId.value),
    refetchInterval: (q) => (q.state.data?.some((p) => p.state === 'unknown') ? CHECKING_MS : REFRESH_MS),
  })
  const byId = computed(() => proxiesById(query.data.value))
  return { ...query, byId }
}

export function useProxySettings() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['proxy-settings', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/proxy-settings', { params: inWorkspace(workspaceId.value) })),
  })
}

export function useQualitySources() {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: ['quality-sources', workspaceId],
    queryFn: () =>
      unwrap(api.GET('/api/workspaces/{workspace_id}/proxies/quality-sources', { params: inWorkspace(workspaceId.value) })),
    staleTime: Infinity,
  })
  const byId = computed(() => new Map((query.data.value ?? []).map((s) => [s.id, s])))
  return { ...query, byId }
}

/** What the other sites say about the same address; asked only when somebody wants to compare. */
export function useQualityComparison(proxyId: Readonly<Ref<string | undefined>>, enabled: Readonly<Ref<boolean>>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['proxy-quality', workspaceId, proxyId],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/proxies/{proxy_id}/quality', {
          params: inWorkspace(workspaceId.value, { proxy_id: proxyId.value! }),
        }),
      ),
    enabled: computed(() => enabled.value && !!proxyId.value),
    staleTime: 60 * 60_000,
  })
}

export function useProxyApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const at = (proxyId: string) => ({ params: inWorkspace(workspaceId.value, { proxy_id: proxyId }) })
  const here = () => ({ params: inWorkspace(workspaceId.value) })

  async function after<T>(work: Promise<T>): Promise<T> {
    const result = await work
    for (const key of ['proxies', 'accounts', 'pools']) void client.invalidateQueries({ queryKey: [key] })
    return result
  }

  return {
    create: (body: ProxyIn) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/proxies', { ...here(), body }))),
    importLines: (body: Schemas['ProxyImport']) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/proxies/import', { ...here(), body }))),
    update: (id: string, body: ProxyUpdate) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/proxies/{proxy_id}', { ...at(id), body }))),
    /** `moveTo`: where its accounts go from now on, needed while there are any. */
    remove: (id: string, moveTo?: string) =>
      after(
        unwrap(
          api.DELETE('/api/workspaces/{workspace_id}/proxies/{proxy_id}', {
            params: { ...inWorkspace(workspaceId.value, { proxy_id: id }), query: { move_to: moveTo } },
          }),
        ),
      ),
    /** Take one out of the list without telling the server yet; answers how to put it back. */
    hide: (id: string) => {
      const key = ['proxies', workspaceId.value]
      const before = client.getQueryData<Proxy[]>(key)
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<Proxy[]>(key, (list) => list?.filter((p) => p.id !== id))
      return () => client.setQueryData(key, before)
    },
    check: (ids: string[] | null) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/proxies/check', { ...here(), body: { ids } }))),
    acceptExit: (id: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/proxies/{proxy_id}/accept-exit', at(id)))),
    distribute: () => after(unwrap(api.POST('/api/workspaces/{workspace_id}/proxies/distribute', here()))),
    localProxies: () => unwrap(api.GET('/api/workspaces/{workspace_id}/proxies/local', here())),
    saveSettings: async (body: ProxySettings) => {
      const saved = await unwrap(api.PUT('/api/workspaces/{workspace_id}/proxy-settings', { ...here(), body }))
      client.setQueryData(['proxy-settings', workspaceId.value], saved)
    },
  }
}
