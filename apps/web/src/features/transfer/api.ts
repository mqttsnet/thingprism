import { useQuery, useQueryClient } from '@tanstack/vue-query'
import type { Ref } from 'vue'

import { useAccountApi } from '@/features/accounts/api'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

export type Preview = Schemas['TransferPreview']
export type IncomingAccount = Schemas['TransferAccount']
export type AccountCheck = Schemas['AccountCheck']
export type CheckRow = Schemas['CheckRow']
export type IfHere = Schemas['ImportChoice']['if_here']
export type Imported = Schemas['TransferImported']
export type LockedFile = Schemas['LockedFile']
export type Move = Schemas['MoveOut']

/** The live channel says when a computer has answered. In case it is interrupted, this asks as well. */
const ANSWER_MS = 3_000

export function useMove(id: Ref<string | null>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['moves', workspaceId, id],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/transfer/moves/{move_id}', { params: inWorkspace(workspaceId.value, { move_id: id.value! }) })),
    enabled: () => !!id.value,
    refetchInterval: (q) => (q.state.data?.state === 'packing' || q.state.data?.waiting ? ANSWER_MS : false),
  })
}

export function useTransferApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const accounts = useAccountApi()
  const here = () => ({ params: inWorkspace(workspaceId.value) })
  const at = (id: string) => ({ params: inWorkspace(workspaceId.value, { move_id: id }) })

  /** A move changes what its accounts are, too. */
  function changed() {
    for (const key of ['moves', 'todo']) void client.invalidateQueries({ queryKey: [key] })
    accounts.changed()
  }
  async function step(work: Promise<Move>): Promise<Move> {
    const move = await work
    client.setQueryData(['moves', workspaceId.value, move.id], move)
    changed()
    return move
  }
  return {
    exportFile: async (body: Schemas['TransferExport']): Promise<Blob> => {
      const { data, error, response } = await api.POST('/api/workspaces/{workspace_id}/transfer/export', { ...here(), body, parseAs: 'blob' })
      return unwrap(Promise.resolve({ data: data as Blob | undefined, error, response }))
    },
    startMove: (body: Schemas['TransferMove']) =>
      step(unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/moves', { ...here(), body }))),
    fetchMove: async (id: string): Promise<Blob> => {
      const { data, error, response } = await api.POST('/api/workspaces/{workspace_id}/transfer/moves/{move_id}/file', { ...at(id), parseAs: 'blob' })
      const file = await unwrap(Promise.resolve({ data: data as Blob | undefined, error, response }))
      changed()
      return file
    },
    finishMove: (id: string) => step(unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/moves/{move_id}/arrived', at(id)))),
    takeMoveBack: (id: string) => step(unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/moves/{move_id}/back', at(id)))),
    preview: (body: LockedFile) => unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/preview', { ...here(), body })),
    check: (body: Schemas['TransferCheck']) => unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/check', { ...here(), body })),
    importFile: async (body: Schemas['TransferImport']): Promise<Imported> => {
      const done = await unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/import', { ...here(), body }))
      accounts.changed()
      return done
    },
  }
}
