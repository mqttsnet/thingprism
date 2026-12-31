import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { useLiveQueries } from '@/shared/live'

/** The official page of one login on a website: open somewhere, or closed and why. */
export type WebView = Schemas['WebViewOut']

const KEY = 'web-views'

export function useWebViews(enabled?: Readonly<Ref<boolean>>) {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: [KEY, workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/web-views', { params: inWorkspace(workspaceId.value) })),
    enabled,
  })
  useLiveQueries({ what: ['web_views'], keys: () => [[KEY, workspaceId.value]] })
  const byAccount = computed(() => new Map((query.data.value ?? []).map((view) => [view.account_id, view])))
  return { ...query, byAccount }
}

export function useWebViewApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const at = (viewId: string) => ({ params: inWorkspace(workspaceId.value, { view_id: viewId }) })

  /** The answer is newer than the list; the list is asked again all the same, for the others. */
  function keep(view: WebView): WebView {
    client.setQueryData<WebView[]>([KEY, workspaceId.value], (list) => [view, ...(list ?? []).filter((v) => v.id !== view.id)])
    void client.invalidateQueries({ queryKey: [KEY] })
    return view
  }

  return {
    /** Opens the page of a login, or brings the open one to the front. */
    open: async (accountId: string, native = false) =>
      keep(
        await unwrap(
          api.POST('/api/workspaces/{workspace_id}/web-views', { params: inWorkspace(workspaceId.value), body: { account_id: accountId, native } }),
        ),
      ),
    /** Silently refreshes `shown_at` on the server for an already-open embedded tab without invalidating cache. */
    touch: (accountId: string) =>
      unwrap(
        api.POST('/api/workspaces/{workspace_id}/web-views', {
          params: inWorkspace(workspaceId.value),
          body: { account_id: accountId, native: true },
        }),
      ),
    close: async (viewId: string) => {
      await unwrap(api.DELETE('/api/workspaces/{workspace_id}/web-views/{view_id}', at(viewId)))
      void client.invalidateQueries({ queryKey: [KEY] })
    },
    zoom: async (viewId: string, percent: number) =>
      keep(await unwrap(api.PUT('/api/workspaces/{workspace_id}/web-views/{view_id}/zoom', { ...at(viewId), body: { percent } }))),
    /** 「登录好了」 */
    confirmSignIn: async (viewId: string) => {
      const view = keep(await unwrap(api.POST('/api/workspaces/{workspace_id}/web-views/{view_id}/signed-in', at(viewId))))
      void client.invalidateQueries({ queryKey: ['accounts'] })
      return view
    },
  }
}
