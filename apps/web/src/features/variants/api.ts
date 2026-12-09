import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type Platform = Schemas['PlatformOut']
export type PlatformFormat = Schemas['FormatOut']
export type Issue = Schemas['Issue']
export type VariantSummary = Schemas['VariantSummary']
export type UpstreamCompare = Schemas['UpstreamCompare']
export type Upstream = Schemas['Upstream']
export type PostContent = Schemas['PostContent']
export type DocumentOut = Schemas['DocumentOut']

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

/** The platform catalog. It only changes with a new server version. */
export function usePlatforms(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['platforms', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/platforms', { params: { path: ws(toValue(workspaceId)) } })),
    staleTime: Infinity,
  })
}

export function platformById(platforms: Platform[] | undefined, id: string | null | undefined): Platform | undefined {
  return platforms?.find((p) => p.id === id)
}

export interface VariantFilter {
  platform?: string | null
  attention?: boolean
  q?: string
}

export function useVariants(workspaceId: MaybeRefOrGetter<string>, filter: MaybeRefOrGetter<VariantFilter>) {
  return useQuery({
    queryKey: computed(() => ['variants', toValue(workspaceId), toValue(filter)]),
    queryFn: () => {
      const f = toValue(filter)
      return unwrap(
        api.GET('/api/workspaces/{workspace_id}/variants', {
          params: {
            path: ws(toValue(workspaceId)),
            query: { platform: f.platform || undefined, attention: f.attention ?? false, q: f.q?.trim() || undefined, limit: 100 },
          },
        }),
      )
    },
    placeholderData: keepPreviousData,
  })
}

export function createVariants(workspaceId: string, workId: string, platforms: string[]) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/works/{work_id}/variants', {
      params: { path: { ...ws(workspaceId), work_id: workId } },
      body: { platforms },
    }),
  )
}

export function deleteVariant(workspaceId: string, documentId: string) {
  return unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/documents/{document_id}', {
      params: { path: { ...ws(workspaceId), document_id: documentId } },
    }),
  )
}

export function getUpstream(workspaceId: string, documentId: string): Promise<UpstreamCompare> {
  return unwrap(
    api.GET('/api/workspaces/{workspace_id}/documents/{document_id}/upstream', {
      params: { path: { ...ws(workspaceId), document_id: documentId } },
    }),
  )
}

export function syncVariant(workspaceId: string, documentId: string, draftVersion: number, action: Schemas['SyncAction']) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/documents/{document_id}/sync', {
      params: { path: { ...ws(workspaceId), document_id: documentId } },
      body: { draft_version: draftVersion, action },
    }),
  )
}
