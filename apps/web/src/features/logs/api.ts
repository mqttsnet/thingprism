import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

export type LogEvent = Schemas['LogEventOut']
export type LogSettings = Schemas['LogSettingsIO']
export type TechnicalLine = Schemas['TechnicalLine']
export type Level = LogEvent['level']
export type Area = LogEvent['area']

export interface LogFilter {
  level?: Level
  area?: Area
  /** Only what is about this account, window, proxy… */
  ref?: string
  q?: string
  limit?: number
}

/** New lines appear by themselves unless the reader paused them. */
const LIVE_MS = 3_000
const LIMIT = 200

export function useLogs(
  filter: Readonly<Ref<LogFilter>>,
  live: Readonly<Ref<boolean>>,
  enabled?: Readonly<Ref<boolean>>,
) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['logs', workspaceId, filter],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/logs', {
          params: {
            ...inWorkspace(workspaceId.value),
            query: { ...filter.value, limit: filter.value.limit ?? LIMIT },
          },
        }),
      ),
    enabled,
    // Filtering keeps what is there until the answer comes.
    placeholderData: keepPreviousData,
    refetchInterval: () => (live.value ? LIVE_MS : false),
  })
}

export function useTrace(traceId: Readonly<Ref<string | undefined>>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['log-trace', workspaceId, traceId],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/logs/traces/{trace_id}', {
          params: inWorkspace(workspaceId.value, { trace_id: traceId.value! }),
        }),
      ),
    enabled: computed(() => !!traceId.value),
  })
}

export function useTechnicalLog(words: Readonly<Ref<string>>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['log-technical', workspaceId, words],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/logs/technical', {
          params: { ...inWorkspace(workspaceId.value), query: { limit: LIMIT, q: words.value } },
        }),
      ),
    placeholderData: keepPreviousData,
    refetchInterval: 5_000,
  })
}

export function useLogSettings() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['log-settings', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/log-settings', { params: inWorkspace(workspaceId.value) })),
  })
}

export function useLogApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const here = () => ({ params: inWorkspace(workspaceId.value) })
  return {
    saveSettings: async (body: LogSettings) => {
      const saved = await unwrap(api.PUT('/api/workspaces/{workspace_id}/log-settings', { ...here(), body }))
      client.setQueryData(['log-settings', workspaceId.value], saved)
    },
    clear: async () => {
      await unwrap(api.DELETE('/api/workspaces/{workspace_id}/logs', here()))
      void client.invalidateQueries({ queryKey: ['logs'] })
    },
    /** The diagnostic package: everything kept, without keys, addresses and conversations. */
    exportFile: async (): Promise<Blob> => {
      const { data, error, response } = await api.POST('/api/workspaces/{workspace_id}/logs/export', { ...here(), parseAs: 'blob' })
      return unwrap(Promise.resolve({ data: data as Blob | undefined, error, response }))
    },
  }
}
