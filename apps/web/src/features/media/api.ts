import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type Asset = Schemas['AssetOut']
export type AssetKind = Schemas['AssetKind']

export const ACCEPT = 'image/png,image/jpeg,image/gif,image/webp,video/mp4,video/quicktime,video/webm'
export const ACCEPT_IMAGES = 'image/png,image/jpeg,image/gif,image/webp'
export const ACCEPT_VIDEOS = 'video/mp4,video/quicktime,video/webm'

export interface AssetFilter {
  q?: string
  kind?: AssetKind | null
  archived?: boolean
}

/** URL of an asset's file. Same-origin, so cookies authenticate it. */
export function assetUrl(workspaceId: string, assetId: string): string {
  return `/api/workspaces/${workspaceId}/assets/${assetId}/content`
}

export function useAssets(workspaceId: MaybeRefOrGetter<string>, filter: MaybeRefOrGetter<AssetFilter>) {
  return useQuery({
    queryKey: computed(() => ['assets', toValue(workspaceId), toValue(filter)]),
    queryFn: () => {
      const f = toValue(filter)
      return unwrap(
        api.GET('/api/workspaces/{workspace_id}/assets', {
          params: {
            path: { workspace_id: toValue(workspaceId) },
            query: { q: f.q?.trim() || undefined, kind: f.kind ?? undefined, archived: f.archived ?? false, limit: 200 },
          },
        }),
      )
    },
    placeholderData: keepPreviousData,
  })
}

/** Upload one file as the raw request body (the server sniffs its type and hashes it). */
export function uploadAsset(workspaceId: string, file: File): Promise<Asset> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/assets', {
      params: { path: { workspace_id: workspaceId }, query: { filename: file.name } },
      body: file as unknown as string,
      bodySerializer: (body: unknown) => body as BodyInit,
      headers: { 'Content-Type': 'application/octet-stream' },
    }),
  )
}

export function updateAsset(workspaceId: string, assetId: string, body: Schemas['AssetUpdate']): Promise<Asset> {
  return unwrap(
    api.PATCH('/api/workspaces/{workspace_id}/assets/{asset_id}', {
      params: { path: { workspace_id: workspaceId, asset_id: assetId } },
      body,
    }),
  )
}

export async function deleteAsset(workspaceId: string, assetId: string): Promise<void> {
  await unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/assets/{asset_id}', {
      params: { path: { workspace_id: workspaceId, asset_id: assetId } },
    }),
  )
}
