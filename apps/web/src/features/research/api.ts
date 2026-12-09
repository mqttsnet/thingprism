import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type SourceSummary = Schemas['SourceSummary']
export type Source = Schemas['SourceOut']
export type SourceKind = Schemas['SourceKind']
export type Excerpt = Schemas['ExcerptOut']
export type SearchResult = Schemas['SearchResultOut']
export type SearchSettings = Schemas['SearchSettingsOut']
export type SearchSettingsIn = Schemas['SearchSettingsIn']

export const SOURCE_ACCEPT = '.txt,.md,.markdown,.pdf,.docx,text/plain,text/markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document'
export const KIND_LABELS: Record<SourceKind, string> = { link: '网页', file: '文件', note: '笔记' }

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

export function useSources(
  workspaceId: MaybeRefOrGetter<string>,
  filter: MaybeRefOrGetter<{ q?: string; kind?: SourceKind | null }>,
) {
  return useQuery({
    queryKey: computed(() => ['sources', toValue(workspaceId), toValue(filter)]),
    queryFn: () => {
      const f = toValue(filter)
      return unwrap(
        api.GET('/api/workspaces/{workspace_id}/sources', {
          params: {
            path: ws(toValue(workspaceId)),
            query: { q: f.q?.trim() || undefined, kind: f.kind ?? undefined, limit: 200 },
          },
        }),
      )
    },
    placeholderData: keepPreviousData,
  })
}

export function useSource(workspaceId: MaybeRefOrGetter<string>, sourceId: MaybeRefOrGetter<string | null>) {
  return useQuery({
    queryKey: computed(() => ['source', toValue(workspaceId), toValue(sourceId)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/sources/{source_id}', {
          params: { path: { ...ws(toValue(workspaceId)), source_id: toValue(sourceId)! } },
        }),
      ),
    enabled: computed(() => !!toValue(sourceId)),
  })
}

export function createLink(workspaceId: string, body: Schemas['LinkCreate']): Promise<Source> {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/sources/links', { params: { path: ws(workspaceId) }, body }))
}

export function createNote(workspaceId: string, body: Schemas['NoteCreate']): Promise<Source> {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/sources/notes', { params: { path: ws(workspaceId) }, body }))
}

export function uploadSourceFile(workspaceId: string, file: File): Promise<Source> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/sources/files', {
      params: { path: ws(workspaceId), query: { filename: file.name } },
      body: file as unknown as string,
      bodySerializer: (body: unknown) => body as BodyInit,
      headers: { 'Content-Type': 'application/octet-stream' },
    }),
  )
}

export function updateSource(workspaceId: string, sourceId: string, title: string): Promise<Source> {
  return unwrap(
    api.PATCH('/api/workspaces/{workspace_id}/sources/{source_id}', {
      params: { path: { ...ws(workspaceId), source_id: sourceId } },
      body: { title },
    }),
  )
}

export async function deleteSource(workspaceId: string, sourceId: string): Promise<void> {
  await unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/sources/{source_id}', {
      params: { path: { ...ws(workspaceId), source_id: sourceId } },
    }),
  )
}

export function refreshSource(workspaceId: string, sourceId: string): Promise<Source> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/sources/{source_id}/refresh', {
      params: { path: { ...ws(workspaceId), source_id: sourceId } },
    }),
  )
}

export function createExcerpt(
  workspaceId: string,
  sourceId: string,
  body: Schemas['ExcerptCreate'],
): Promise<Excerpt> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/sources/{source_id}/excerpts', {
      params: { path: { ...ws(workspaceId), source_id: sourceId } },
      body,
    }),
  )
}

export async function deleteExcerpt(workspaceId: string, sourceId: string, excerptId: string): Promise<void> {
  await unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/sources/{source_id}/excerpts/{excerpt_id}', {
      params: { path: { ...ws(workspaceId), source_id: sourceId, excerpt_id: excerptId } },
    }),
  )
}

export function searchWeb(workspaceId: string, query: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/research/search', { params: { path: ws(workspaceId) }, body: { query } }),
  )
}

export function useSearchSettings(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['search-settings', toValue(workspaceId)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/research/settings', { params: { path: ws(toValue(workspaceId)) } }),
      ),
    enabled: computed(() => toValue(enabled)),
  })
}

export function putSearchSettings(workspaceId: string, body: SearchSettingsIn): Promise<SearchSettings> {
  return unwrap(api.PUT('/api/workspaces/{workspace_id}/research/settings', { params: { path: ws(workspaceId) }, body }))
}
