import { computed } from 'vue'

import type { RailStatus } from '@/app/navigation'
import { t } from '@/shared/i18n/text'

import { usePools } from './api'

const LOW_POOL_PERCENT = 20

/** Rail health dot for pools: red when a non-empty pool has no usable account, amber when low. */
export function usePoolHealth() {
  const pools = usePools()
  return computed<RailStatus | null>(() => {
    const list = pools.data.value ?? []
    const exhausted = list.filter((p) => p.members.length > 0 && !p.next_account_id).length
    if (exhausted) return { tone: 'error', count: exhausted, label: t('pools.healthEmpty', { count: exhausted }) }
    const low = list.filter((p) => p.remaining !== null && p.remaining < LOW_POOL_PERCENT).length
    if (low) return { tone: 'warn', count: low, label: t('pools.healthLow', { count: low }) }
    return null
  })
}
