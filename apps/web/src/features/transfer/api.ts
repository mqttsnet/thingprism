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

export function useTransferApi() {
  const workspaceId = useWorkspaceId()
  const accounts = useAccountApi()
  const here = () => ({ params: inWorkspace(workspaceId.value) })
  return {
    exportFile: async (body: Schemas['TransferExport']): Promise<Blob> => {
      const { data, error, response } = await api.POST('/api/workspaces/{workspace_id}/transfer/export', { ...here(), body, parseAs: 'blob' })
      return unwrap(Promise.resolve({ data: data as Blob | undefined, error, response }))
    },
    preview: (body: LockedFile) => unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/preview', { ...here(), body })),
    check: (body: Schemas['TransferCheck']) => unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/check', { ...here(), body })),
    importFile: async (body: Schemas['TransferImport']): Promise<Imported> => {
      const done = await unwrap(api.POST('/api/workspaces/{workspace_id}/transfer/import', { ...here(), body }))
      accounts.changed()
      return done
    },
  }
}
