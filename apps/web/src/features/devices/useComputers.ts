import { computed } from 'vue'

import { useDevices } from './api'
import { ownComputers, readyDevices } from './rights'
import type { DeviceAllow } from './api'

/** The computers something can be done on now, this one first, and what is missing when there is none. */
export function useComputers(right: keyof DeviceAllow) {
  const devices = useDevices()
  const ready = computed(() => readyDevices(devices.data.value ?? [], right))
  /** `computer`: none of one's own is connected; `online`: they are all off. */
  const lacks = computed<'computer' | 'online' | null>(() => {
    const all = devices.data.value
    if (!all || ready.value.length) return null
    return ownComputers(all).length ? 'online' : 'computer'
  })
  /** Whether one of them is this person's: what programs a computer runs only its owner decides. */
  const own = computed(() => ownComputers(devices.data.value ?? []).length > 0)
  return { ready, lacks, own }
}
