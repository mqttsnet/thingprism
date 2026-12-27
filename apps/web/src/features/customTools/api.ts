import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

/** A program somebody added to a computer by its command, for an AI that is not built in. */
export type CustomTool = Schemas['CustomToolOut']
export type CustomToolFields = Schemas['CustomToolIn']

export function useCustomTools(deviceId: MaybeRefOrGetter<string | null | undefined>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['custom-tools', workspaceId, computed(() => toValue(deviceId) ?? null)],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/devices/{device_id}/custom-tools', {
          params: inWorkspace(workspaceId.value, { device_id: toValue(deviceId)! }),
        }),
      ),
    enabled: computed(() => !!toValue(deviceId)),
  })
}

export function useCustomToolApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const on = (deviceId: string) => ({ params: inWorkspace(workspaceId.value, { device_id: deviceId }) })
  const at = (deviceId: string, toolId: string) => ({ params: inWorkspace(workspaceId.value, { device_id: deviceId, tool_id: toolId }) })

  /** A tool is a provider as well, and its name stands at accounts, windows and pools. */
  async function after<T>(work: Promise<T>): Promise<T> {
    const result = await work
    await Promise.all(['custom-tools', 'providers', 'vendors'].map((key) => client.invalidateQueries({ queryKey: [key] })))
    return result
  }

  return {
    /** The computer looks for the program first, which can take a moment. */
    save: (deviceId: string, body: CustomToolFields, toolId?: string) =>
      after(
        unwrap(
          toolId
            ? api.PUT('/api/workspaces/{workspace_id}/devices/{device_id}/custom-tools/{tool_id}', { ...at(deviceId, toolId), body })
            : api.POST('/api/workspaces/{workspace_id}/devices/{device_id}/custom-tools', { ...on(deviceId), body }),
        ),
      ),
    remove: (tool: CustomTool) =>
      after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/devices/{device_id}/custom-tools/{tool_id}', at(tool.device_id, tool.id)))),
  }
}
