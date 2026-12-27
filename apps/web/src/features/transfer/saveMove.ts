import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { saveFile } from '@/shared/lib/download'

import { useTransferApi } from './api'

/** 「thingprism-账号-2026-12-28.tpx」 */
export const exportName = () => `${t('transfer.export.fileName', { date: new Date().toISOString().slice(0, 10) })}.tpx`

/** Fetch the file of a move and save it. With that the sign-ins have left this computer. */
export function useSaveMove() {
  const api = useTransferApi()
  return async (id: string): Promise<boolean> => {
    const file = await attempt(api.fetchMove(id), t('common.failed'))
    if (file) saveFile(exportName(), file.value)
    return !!file
  }
}
