import { useVendors } from '@/features/accounts/vendors'
import { traceLog } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { toastDone, toastError, toastInfo } from '@/shared/ui/toast'

import type { ToolPackage } from './cliTools'

/** Says how installing or upgrading a tool has ended. It takes minutes, so whoever began it may be elsewhere by then. */
export function useSayEnded() {
  const { providerName } = useVendors()
  return (ended: ToolPackage) => {
    const tool = providerName(ended.provider)
    if (ended.state === 'done' && ended.reason) return toastInfo(reasonText(ended.reason))
    if (ended.state === 'done') {
      return toastDone(t(ended.action === 'install' ? 'devices.cli.installedOk' : 'devices.cli.upgraded', { tool, version: ended.version ?? '' }).trim())
    }
    const run = traceLog(ended.trace_id)
    toastError(reasonText(ended.reason) || t('common.failed'), run && { label: t('common.viewLog'), run })
  }
}
