import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { useSession } from '@/app/auth/session'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { rememberById } from '@/shared/lib/remember'

import { belongsTo } from './rights'

/** A computer, with whether it belongs to the person who is signed in (./rights.ts). */
export type Device = Schemas['DeviceOut'] & { own: boolean }
export type DeviceAllow = Schemas['DeviceAllow']
type OpenMode = Schemas['ToolPath']['mode']

const devicesById = rememberById<Device>()

export function useDevices() {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: ['devices', workspaceId],
    queryFn: () => fetchDevices(workspaceId.value),
    refetchInterval: 20_000,
  })
  const byId = computed(() => devicesById(query.data.value))
  /** The computer the app runs on, when it runs on one. */
  const here = computed(() => query.data.value?.find((d) => d.is_this))
  return { ...query, byId, here }
}

export async function fetchDevices(workspaceId: string): Promise<Device[]> {
  const who = useSession().user
  const devices = await unwrap(api.GET('/api/workspaces/{workspace_id}/devices', { params: inWorkspace(workspaceId) }))
  // The server's own has no name until somebody gives it one.
  return devices.map((device) => ({ ...device, name: device.name || t('devices.thisServer'), own: belongsTo(device, who) }))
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
    /** `signOut`: it also deletes the sign-ins made here on it, as soon as it is online. */
    remove: (id: string, signOut = false) =>
      after(
        unwrap(
          api.DELETE('/api/workspaces/{workspace_id}/devices/{device_id}', {
            params: { ...at(id).params, query: { sign_out: signOut } },
          }),
        ),
      ),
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
    installTool: (id: string, provider: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/devices/{device_id}/tools/{provider}/install', tool(id, provider)))),
    upgradeTool: (id: string, provider: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/devices/{device_id}/tools/{provider}/upgrade', tool(id, provider)))),
    applyToolAccount: (id: string, provider: string, body: Schemas['ToolApplyAccountIn']) =>
      after(
        unwrap(
          api.POST('/api/workspaces/{workspace_id}/devices/{device_id}/tools/{provider}/apply-account', { ...tool(id, provider), body }),
        ),
      ),
    applyToolGateway: (id: string, provider: string, body: Schemas['ToolApplyGatewayIn']) =>
      after(
        unwrap(
          api.POST('/api/workspaces/{workspace_id}/devices/{device_id}/tools/{provider}/apply-gateway', { ...tool(id, provider), body }),
        ),
      ),
    revertToolAccount: (id: string, provider: string) =>
      after(
        unwrap(api.POST('/api/workspaces/{workspace_id}/devices/{device_id}/tools/{provider}/revert-account', tool(id, provider))),
      ),
  }
}
