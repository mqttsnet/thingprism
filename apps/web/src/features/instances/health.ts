import { computed } from 'vue'

import type { RailStatus } from '@/app/navigation'
import { t } from '@/shared/i18n/text'

import { useInstances } from './api'

/** Rail health dot for work windows: red when any window failed, amber when waiting for input. */
export function useInstanceHealth() {
  const instances = useInstances()
  return computed<RailStatus | null>(() => {
    const list = instances.data.value ?? []
    const failed = list.filter((w) => w.state === 'failed').length
    if (failed) return { tone: 'error', count: failed, label: t('windows.healthFailed', { count: failed }) }
    const waiting = list.filter((w) => w.state === 'waiting').length
    if (waiting) return { tone: 'warn', count: waiting, label: t('windows.healthWaiting', { count: waiting }) }
    return null
  })
}
