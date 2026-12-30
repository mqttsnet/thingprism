import { computed } from 'vue'

import type { RailStatus } from '@/app/navigation'
import { t } from '@/shared/i18n/text'

import { useProxies } from './api'

/** Rail health dot for proxies: red when any proxy is down, amber when an exit country changed. */
export function useProxyHealth() {
  const proxies = useProxies()
  return computed<RailStatus | null>(() => {
    const list = proxies.data.value ?? []
    const down = list.filter((p) => p.state === 'down').length
    if (down) return { tone: 'error', count: down, label: t('proxies.healthDown', { count: down }) }
    const changed = list.filter((p) => p.state === 'changed').length
    if (changed) return { tone: 'warn', count: changed, label: t('proxies.healthChanged', { count: changed }) }
    return null
  })
}
