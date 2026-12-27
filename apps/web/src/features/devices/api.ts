import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

export type Device = Schemas['DeviceOut']
export type DeviceRoute = Schemas['DeviceRoute']
export type DeviceAllow = Schemas['DeviceAllow']
export type RouteKind = DeviceRoute['kind']
type OpenMode = Schemas['ToolPath']['mode']

export function useDevices() {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: ['devices', workspaceId],
    queryFn: () => fetchDevices(workspaceId.value),
    refetchInterval: 20_000,
  })
  const byId = computed(() => new Map((query.data.value ?? []).map((d) => [d.id, d])))
  /** The computer the app runs on, when it runs on one. */
  const own = computed(() => query.data.value?.find((d) => d.is_this))
  return { ...query, byId, own }
}

export function fetchDevices(workspaceId: string) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/devices', { params: inWorkspace(workspaceId) }))
}

export function useDeviceApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const at = (id: string) => ({ params: inWorkspace(workspaceId.value, { device_id: id }) })
  const tool = (id: string, provider: string) => ({ params: inWorkspace(workspaceId.value, { device_id: id, provider }) })

  async function after<T>(work: Promise<T>): Promise<T> {
    const result = await work
    for (const key of ['devices', 'instances', 'accounts']) void client.invalidateQueries({ queryKey: [key] })
    return result
  }

  return {
    update: (id: string, body: Schemas['DeviceUpdate']) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/devices/{device_id}', { ...at(id), body }))),
    remove: (id: string) => after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/devices/{device_id}', at(id)))),
    /** Take one out of the list without telling the server yet; answers how to put it back. */
    hide: (id: string) => {
      const key = ['devices', workspaceId.value]
      const before = client.getQueryData<Device[]>(key)
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<Device[]>(key, (list) => list?.filter((d) => d.id !== id))
      return () => client.setQueryData(key, before)
    },
    scan: (id: string) => after(unwrap(api.POST('/api/workspaces/{workspace_id}/devices/{device_id}/scan', at(id)))),
    toolCandidates: (id: string, provider: string, mode: OpenMode) =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/devices/{device_id}/tools/{provider}/candidates', {
          params: { ...tool(id, provider).params, query: { mode } },
        }),
      ),
    /** `path` null: let the computer look for it again. */
    setToolPath: (id: string, provider: string, mode: OpenMode, path: string | null) =>
      after(
        unwrap(
          api.PUT('/api/workspaces/{workspace_id}/devices/{device_id}/tools/{provider}', { ...tool(id, provider), body: { mode, path } }),
        ),
      ),
  }
}
