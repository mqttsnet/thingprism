import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { timeZone } from '@/features/usage/api'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { linesOf } from '@/shared/api/lines'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

export type Gateway = Schemas['GatewayOut']
export type GatewayApp = Schemas['GatewayAppOut']
export type GatewayAppUpdate = Schemas['GatewayAppUpdate']
export type GatewayModel = Schemas['GatewayModelOut']
export type GatewayTestOut = Schemas['GatewayTestOut']
export type GatewayRequest = Schemas['GatewayRequestOut']
export type GatewayRequestStats = Schemas['GatewayRequestStats']
export type GatewayRequestStatusFilter = 'all' | 'ok' | 'error' | 'fallback'
export type GatewayRequestOriginFilter = 'all' | 'local' | 'lan' | 'remote'
export type Scope = Gateway['scope']

export function useGateway(enabled: MaybeRefOrGetter<boolean> = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['gateway', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/gateway', { params: inWorkspace(workspaceId.value) })),
    enabled: computed(() => toValue(enabled)),
    refetchInterval: 30_000,
  })
}

/** `everyMs`: more often while somebody waits for an application's first request. */
export function useGatewayApps(everyMs = 15_000, enabled: MaybeRefOrGetter<boolean> = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['gateway-apps', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/gateway/apps', { params: inWorkspace(workspaceId.value) })),
    enabled: computed(() => toValue(enabled)),
    refetchInterval: everyMs,
  })
}

/** Nobody's service lists it: the name is there because somebody has typed it. */
export const isTyped = (model: Pick<GatewayModel, 'order'>) => model.order.length > 0 && model.order.every((s) => s.typed)

const WHICH = {
  talk: (all: GatewayModel[]) => all.filter((m) => !m.makes),
  other: (all: GatewayModel[]) => all.filter((m) => m.makes),
  all: undefined,
}

/** Models that hold a conversation, unless somebody asks for the `other` ones (embeddings, pictures, speech). */
export function useGatewayModels(which: keyof typeof WHICH = 'talk') {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['gateway-models', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/gateway/models', { params: inWorkspace(workspaceId.value) })),
    select: WHICH[which],
  })
}

export interface RequestFilters {
  appId?: string | null
  status?: GatewayRequestStatusFilter
  origin?: GatewayRequestOriginFilter
  model?: string
  limit?: number
}

export function useGatewayRequests(filters: MaybeRefOrGetter<RequestFilters> = {}) {
  const workspaceId = useWorkspaceId()
  const current = computed(() => toValue(filters))
  return useQuery({
    queryKey: computed(() => ['gateway-requests', workspaceId.value, current.value]),
    queryFn: () => {
      const f = current.value
      const query: Record<string, string | number> = {}
      if (f.appId) query.app_id = f.appId
      if (f.status && f.status !== 'all') query.status = f.status
      if (f.origin && f.origin !== 'all') query.origin = f.origin
      if (f.model?.trim()) query.model = f.model.trim()
      if (f.limit) query.limit = f.limit
      return unwrap(
        api.GET('/api/workspaces/{workspace_id}/gateway/requests', {
          params: { ...inWorkspace(workspaceId.value), query },
        }),
      )
    },
    placeholderData: keepPreviousData,
    refetchInterval: 5_000,
  })
}

export function gatewayRequestsExportUrl(workspaceId: string, filters: RequestFilters = {}): string {
  const params = new URLSearchParams()
  if (filters.appId) params.set('app_id', filters.appId)
  if (filters.status && filters.status !== 'all') params.set('status', filters.status)
  if (filters.origin && filters.origin !== 'all') params.set('origin', filters.origin)
  if (filters.model?.trim()) params.set('model', filters.model.trim())
  const qs = params.toString()
  return `/api/workspaces/${workspaceId}/gateway/requests/export${qs ? `?${qs}` : ''}`
}

export function useGatewayRequestStats(appId: MaybeRefOrGetter<string | null> = null) {
  const workspaceId = useWorkspaceId()
  const currentApp = computed(() => toValue(appId))
  return useQuery({
    queryKey: computed(() => ['gateway-request-stats', workspaceId.value, currentApp.value]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/gateway/requests/stats', {
          params: {
            ...inWorkspace(workspaceId.value),
            query: { hours: '24', ...(currentApp.value ? { app_id: currentApp.value } : {}) },
          },
        }),
      ),
    refetchInterval: 15_000,
  })
}

/** How many requests came in each hour of today, where the reader is. */
export function useGatewayToday(enabled: MaybeRefOrGetter<boolean> = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['gateway-today', workspaceId],
    queryFn: async () => {
      const query = { hours: '1', tz: timeZone() } as const
      const stats = await unwrap(
        api.GET('/api/workspaces/{workspace_id}/gateway/requests/stats', { params: { ...inWorkspace(workspaceId.value), query } }),
      )
      return stats.today ?? []
    },
    enabled: computed(() => toValue(enabled)),
    refetchInterval: 60_000,
  })
}

async function tested(request: Parameters<typeof linesOf>[0], answers?: (afterMs: number) => void): Promise<GatewayTestOut> {
  for await (const step of linesOf<Schemas['GatewayTestStep']>(request)) {
    if (step.result) return step.result
    if (typeof step.answers_after_ms === 'number') answers?.(step.answers_after_ms)
  }
  throw new Error('the test ended without a result')
}

export function useGatewayApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const here = () => ({ params: inWorkspace(workspaceId.value) })
  const app = (id: string) => ({ params: inWorkspace(workspaceId.value, { app_id: id }) })
  const named = (name: string) => ({ params: inWorkspace(workspaceId.value, { name }) })

  async function after<T>(work: Promise<T>, ...keys: string[]): Promise<T> {
    const result = await work
    for (const key of keys) void client.invalidateQueries({ queryKey: [key] })
    return result
  }

  return {
    update: async (body: Schemas['GatewaySettingsIn']) => {
      const gateway = await unwrap(api.PUT('/api/workspaces/{workspace_id}/gateway', { ...here(), body }))
      client.setQueryData(['gateway', workspaceId.value], gateway)
      return gateway
    },
    createApp: (body: Schemas['GatewayAppIn']) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/gateway/apps', { ...here(), body })), 'gateway-apps'),
    updateApp: (id: string, body: GatewayAppUpdate) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/gateway/apps/{app_id}', { ...app(id), body })), 'gateway-apps'),
    removeApp: (id: string) =>
      after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/gateway/apps/{app_id}', app(id))), 'gateway-apps'),
    restoreApp: (id: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/gateway/apps/{app_id}/restore', app(id))), 'gateway-apps'),
    rotateKey: (id: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/gateway/apps/{app_id}/rotate', app(id))), 'gateway-apps'),
    updateModel: (name: string, body: Schemas['GatewayModelUpdate']) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/gateway/models/{name}', { ...named(name), body })), 'gateway-models'),
    refreshModels: () =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/gateway/models/refresh', here())), 'gateway-models'),
    /**
     * It tells what became of the account as well, and reads its list of models by the way. `answers`: it has
     * answered, and whether it can use tools is being tried.
     */
    testModel: (body: Schemas['GatewayTestIn'], answers?: (afterMs: number) => void) =>
      after(tested(api.POST('/api/workspaces/{workspace_id}/gateway/models/test/steps', { ...here(), body, parseAs: 'stream' }), answers), 'gateway-models', 'accounts', 'pools'),
    /** What is behind a key that nobody has added yet. Nothing is kept of it, here either. */
    readKey: (body: Schemas['UnsavedKeyIn']) => unwrap(api.POST('/api/workspaces/{workspace_id}/unsaved-keys/models', { ...here(), body })),
    testKey: (body: Schemas['UnsavedKeyTestIn'], answers?: (afterMs: number) => void) =>
      tested(api.POST('/api/workspaces/{workspace_id}/unsaved-keys/test/steps', { ...here(), body, parseAs: 'stream' }), answers),
    addAlias: (body: Schemas['GatewayAliasIn']) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/gateway/aliases', { ...here(), body })), 'gateway-models'),
    removeAlias: (name: string) =>
      after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/gateway/aliases/{name}', named(name))), 'gateway-models'),
  }
}
