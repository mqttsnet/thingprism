import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

export type ToolkitItem = Schemas['ToolkitItemOut']
export type ToolkitDetail = Schemas['ToolkitItemDetail']
export type ToolkitRenewed = Schemas['ToolkitRenewed']
export type ToolkitPreview = Schemas['ToolkitPreview']
export type ToolkitUpdate = Schemas['ToolkitItemUpdate']
export type ToolkitSource = Schemas['ToolkitSourceOut']
export type Kind = ToolkitItem['kind']

export function fetchToolkit(workspaceId: string) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/toolkit', { params: inWorkspace(workspaceId) }))
}

export function useToolkit() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['toolkit', workspaceId],
    queryFn: () => fetchToolkit(workspaceId.value),
    refetchInterval: 60_000,
  })
}

export function useToolkitItem(id: Readonly<Ref<string | undefined>>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['toolkit-item', workspaceId, id],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/toolkit/{item_id}', { params: inWorkspace(workspaceId.value, { item_id: id.value! }) }),
      ),
    enabled: computed(() => !!id.value),
    staleTime: 15_000,
  })
}

export function useToolkitSources() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['toolkit-sources', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/toolkit/sources', { params: inWorkspace(workspaceId.value) })),
  })
}

/** An entry with one tool switched on or off. */
function turned(entry: ToolkitItem, provider: string, on: boolean): ToolkitItem {
  return { ...entry, enabled_for: [...entry.enabled_for.filter((p) => p !== provider), ...(on ? [provider] : [])] }
}

export function useToolkitApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const here = () => ({ params: inWorkspace(workspaceId.value) })
  const item = (id: string) => ({ params: inWorkspace(workspaceId.value, { item_id: id }) })
  const listKey = () => ['toolkit', workspaceId.value]

  /** Whatever the outcome, the lists are read again: a mark that was refused turns back. */
  async function after<T>(work: Promise<T>, includeSources = false): Promise<T> {
    try {
      return await work
    } finally {
      void client.invalidateQueries({ queryKey: listKey() })
      void client.invalidateQueries({ queryKey: ['toolkit-item', workspaceId.value] })
      if (includeSources) void client.invalidateQueries({ queryKey: ['toolkit-sources', workspaceId.value] })
    }
  }

  /** A mark in the table turns at once, before the server has written the tool's configuration. */
  function show(change: (item: ToolkitItem) => ToolkitItem) {
    void client.cancelQueries({ queryKey: listKey() })
    client.setQueryData<ToolkitItem[]>(listKey(), (list) => list?.map(change))
  }

  return {
    check: (kind: Kind, text: string) =>
      unwrap(api.POST('/api/workspaces/{workspace_id}/toolkit/check', { ...here(), body: { kind, text } })),
    read: (id: string) => unwrap(api.GET('/api/workspaces/{workspace_id}/toolkit/{item_id}', item(id))),
    add: (body: Schemas['ToolkitItemIn']) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/toolkit', { ...here(), body })), true),
    update: (id: string, body: ToolkitUpdate) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/toolkit/{item_id}', { ...item(id), body }))),
    remove: (id: string) => after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/toolkit/{item_id}', item(id))), true),
    enable: (id: string, provider: string, enabled: boolean) => {
      show((entry) => (entry.id === id ? turned(entry, provider, enabled) : entry))
      return after(
        unwrap(api.PUT('/api/workspaces/{workspace_id}/toolkit/{item_id}/enabled', { ...item(id), body: { provider, enabled } })),
      )
    },
    enableColumn: (kind: Kind, provider: string, enabled: boolean) => {
      show((entry) => (entry.kind === kind ? turned(entry, provider, enabled) : entry))
      return after(
        unwrap(api.PUT('/api/workspaces/{workspace_id}/toolkit/columns', { ...here(), body: { kind, provider, enabled } })),
      )
    },
    /** `replace`: also what somebody has changed in it since. Without that it is refused, see `changedFiles`. */
    upgrade: (id: string, replace = false) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/toolkit/{item_id}/update', { ...item(id), body: { replace } }))),
    test: (id: string) => after(unwrap(api.POST('/api/workspaces/{workspace_id}/toolkit/{item_id}/test', item(id)))),
    /** Answers the server's own page for signing in; the entry changes by itself when that is done. */
    signIn: (id: string) => unwrap(api.POST('/api/workspaces/{workspace_id}/toolkit/{item_id}/sign-in', item(id))),
    signOut: (id: string) => after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/toolkit/{item_id}/sign-in', item(id)))),
    unify: (id: string) => after(unwrap(api.POST('/api/workspaces/{workspace_id}/toolkit/{item_id}/unify', { ...item(id), body: {} }))),
    saveSources: (body: Schemas['ToolkitSourceIn'][]) =>
      after(unwrap(api.PUT('/api/workspaces/{workspace_id}/toolkit/sources', { ...here(), body })), true),
    sync: () => after(unwrap(api.POST('/api/workspaces/{workspace_id}/toolkit/sync', here())), true),
    /** Take one off the list until it can no longer be taken back; answers how to put it back. */
    hide: (id: string) => {
      const before = client.getQueryData<ToolkitItem[]>(listKey())
      void client.cancelQueries({ queryKey: listKey() })
      client.setQueryData<ToolkitItem[]>(listKey(), (list) => list?.filter((entry) => entry.id !== id))
      return () => client.setQueryData(listKey(), before)
    },
  }
}
