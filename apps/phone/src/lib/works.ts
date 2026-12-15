import { api, unwrap } from '@/shared/api/client'

/** One work, read once (the pages that show a work use `useWork` from the web app). */
export function getWork(workspaceId: string, workId: string) {
  return unwrap(
    api.GET('/api/workspaces/{workspace_id}/works/{work_id}', {
      params: { path: { workspace_id: workspaceId, work_id: workId } },
    }),
  )
}
