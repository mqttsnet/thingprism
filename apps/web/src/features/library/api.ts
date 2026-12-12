import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type WorkSummary = Schemas['WorkSummary']
export type WorkDetail = Schemas['WorkDetail']
export type RevisionSummary = Schemas['RevisionSummary']
export type RevisionOut = Schemas['RevisionOut']
export type RevisionResult = Schemas['RevisionResult']
export type ExportFormat = Schemas['ExportFormat']

export const REASON_LABELS: Record<Schemas['RevisionReason'], string> = {
  save: '保存',
  close: '离开编辑器',
  checkpoint: '定时检查点',
  restore: '恢复旧版本',
  conflict: '冲突时保留',
  ai_before: '采纳 AI 建议前',
  ai_accept: '采纳 AI 建议',
  derive: '从母稿生成',
  sync: '按母稿更新',
  publish: '提交发布',
  import: '从旧版导入',
}

export const EXPORT_FORMATS: { key: ExportFormat; label: string }[] = [
  { key: 'html', label: 'HTML 网页包（含图片）' },
  { key: 'markdown', label: 'Markdown（含图片）' },
  { key: 'text', label: '纯文本' },
]

export function useWorks(
  workspaceId: MaybeRefOrGetter<string>,
  filter: MaybeRefOrGetter<{ q?: string; archived?: boolean; limit?: number }>,
) {
  return useQuery({
    queryKey: computed(() => ['works', toValue(workspaceId), toValue(filter)]),
    queryFn: () => {
      const f = toValue(filter)
      return unwrap(
        api.GET('/api/workspaces/{workspace_id}/works', {
          params: {
            path: { workspace_id: toValue(workspaceId) },
            query: { q: f.q?.trim() || undefined, archived: f.archived ?? false, limit: f.limit ?? 100 },
          },
        }),
      )
    },
    placeholderData: keepPreviousData,
  })
}

export function useWork(workspaceId: MaybeRefOrGetter<string>, workId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['work', toValue(workspaceId), toValue(workId)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/works/{work_id}', {
          params: { path: { workspace_id: toValue(workspaceId), work_id: toValue(workId) } },
        }),
      ),
  })
}

export function useRevisions(workspaceId: MaybeRefOrGetter<string>, documentId: MaybeRefOrGetter<string | undefined>) {
  return useQuery({
    queryKey: computed(() => ['revisions', toValue(workspaceId), toValue(documentId)]),
    enabled: computed(() => !!toValue(documentId)),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/documents/{document_id}/revisions', {
          params: { path: { workspace_id: toValue(workspaceId), document_id: toValue(documentId)! } },
        }),
      ),
  })
}

export function createWork(workspaceId: string, title = ''): Promise<WorkDetail> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/works', {
      params: { path: { workspace_id: workspaceId } },
      body: { title },
    }),
  )
}

export function updateWork(workspaceId: string, workId: string, body: Schemas['WorkUpdate']): Promise<WorkDetail> {
  return unwrap(
    api.PATCH('/api/workspaces/{workspace_id}/works/{work_id}', {
      params: { path: { workspace_id: workspaceId, work_id: workId } },
      body,
    }),
  )
}

/** Remove the 含 AI 生成内容 label (admins; recorded in the audit log). */
export function clearAiLabel(workspaceId: string, workId: string): Promise<WorkDetail> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/works/{work_id}/ai-label/clear', {
      params: { path: { workspace_id: workspaceId, work_id: workId } },
    }),
  )
}

export function getRevision(workspaceId: string, revisionId: string): Promise<RevisionOut> {
  return unwrap(
    api.GET('/api/workspaces/{workspace_id}/revisions/{revision_id}', {
      params: { path: { workspace_id: workspaceId, revision_id: revisionId } },
    }),
  )
}

export function restoreRevision(workspaceId: string, revisionId: string, draftVersion: number): Promise<RevisionResult> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/revisions/{revision_id}/restore', {
      params: { path: { workspace_id: workspaceId, revision_id: revisionId } },
      body: { draft_version: draftVersion },
    }),
  )
}

export function exportUrl(workspaceId: string, revisionId: string, format: ExportFormat): string {
  return `/api/workspaces/${workspaceId}/revisions/${revisionId}/export?format=${format}`
}
