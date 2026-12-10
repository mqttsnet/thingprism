import { api, unwrap, type Schemas } from '@/shared/api/client'
import { docKey, type DocNode } from '@/shared/lib/doc'

export type Draft = Schemas['DraftOut']
export type RevisionResult = Schemas['RevisionResult']
export type RevisionReason = NonNullable<Schemas['RevisionCreate']['reason']>

export type Fields = Record<string, unknown>

/** What the editor holds: title, document, cover and (platform versions) platform fields. */
export interface Snapshot {
  title: string
  body: DocNode
  cover: string | null
  fields?: Fields
}

export function snapshotOf(draft: Draft): Snapshot {
  return {
    title: draft.title,
    body: draft.body as unknown as DocNode,
    cover: draft.cover_asset_id,
    fields: draft.fields as Fields,
  }
}

function fieldsKey(fields: Fields | undefined): string {
  const entries = Object.entries(fields ?? {}).sort(([a], [b]) => a.localeCompare(b))
  return JSON.stringify(entries)
}

/** Whether two snapshots would be stored the same. */
export function sameContent(a: Snapshot, b: Snapshot): boolean {
  return (
    a.title === b.title &&
    a.cover === b.cover &&
    docKey(a.body) === docKey(b.body) &&
    fieldsKey(a.fields) === fieldsKey(b.fields)
  )
}

function path(workspaceId: string, documentId: string) {
  return { params: { path: { workspace_id: workspaceId, document_id: documentId } } }
}

export function getDraft(workspaceId: string, documentId: string): Promise<Draft> {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/documents/{document_id}/draft', path(workspaceId, documentId)))
}

export function saveDraft(workspaceId: string, documentId: string, version: number, s: Snapshot): Promise<Draft> {
  return unwrap(
    api.PUT('/api/workspaces/{workspace_id}/documents/{document_id}/draft', {
      ...path(workspaceId, documentId),
      body: {
        version,
        title: s.title,
        body: s.body as unknown as Record<string, unknown>,
        cover_asset_id: s.cover,
        fields: s.fields ?? {},
      },
    }),
  )
}

/** Record a revision. With ``draftVersion`` the draft is saved in the same request. */
export function createRevision(
  workspaceId: string,
  documentId: string,
  s: Snapshot,
  reason: RevisionReason,
  draftVersion: number | null,
  keepalive = false,
): Promise<RevisionResult> {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/documents/{document_id}/revisions', {
      ...path(workspaceId, documentId),
      keepalive,
      body: {
        title: s.title,
        body: s.body as unknown as Record<string, unknown>,
        cover_asset_id: s.cover,
        fields: s.fields ?? {},
        reason,
        draft_version: draftVersion,
      },
    }),
  )
}
