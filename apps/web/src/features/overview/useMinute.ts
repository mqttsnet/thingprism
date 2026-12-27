import { ref, watch, type Ref } from 'vue'

import { useIntervalFn } from '@/shared/lib/useIntervalFn'

import { minuteOf, settling, type Now } from './activity'

const EVERY_MS = 2000
/** A minute of them. */
export const SAMPLES = 30

/** The tokens of the last minute as time goes on, and the small curve of them. It starts empty. */
export function useMinute(now: Readonly<Ref<Now | null>>) {
  const at = ref(Date.now())
  const samples = ref<number[]>([])

  watch(now, () => (at.value = Date.now()))
  useIntervalFn(() => {
    if (!now.value) return
    const time = Date.now()
    samples.value = [...samples.value, minuteOf(now.value, time)].slice(-SAMPLES)
    // Nothing used in the last minute: nothing on the page depends on the time.
    if (settling(now.value, at.value)) at.value = time
  }, EVERY_MS)

  return { at, samples }
}
