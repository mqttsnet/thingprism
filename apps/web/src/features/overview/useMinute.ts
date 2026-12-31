import { ref, watch, type Ref } from 'vue'

import { useIntervalFn } from '@/shared/lib/useIntervalFn'

import { minuteOf, settling, type Now } from './activity'

const EVERY_MS = 2000
const MINUTE_MS = 60_000
/** A minute of them. */
export const SAMPLES = 30

/** Build initial 2-second rolling samples from the server's last-minute history so the sparkline is crisp on first paint. */
export function seedSamples(now: Now | null, time: number): number[] {
  if (!now) return Array.from({ length: SAMPLES }, () => 0)
  const items = [...now.before.all, ...now.answers]
  return Array.from({ length: SAMPLES }, (_, i) => {
    const t = time - (SAMPLES - 1 - i) * EVERY_MS
    const from = t - MINUTE_MS
    return items.reduce((total, one) => (one.at > from && one.at <= t ? total + one.tokens : total), 0)
  })
}

/** The tokens of the last minute as time goes on, and the small curve of them. */
export function useMinute(now: Readonly<Ref<Now | null>>) {
  const at = ref(Date.now())
  const samples = ref<number[]>(seedSamples(now.value, at.value))

  watch(now, (next, prev) => {
    const time = Date.now()
    at.value = time
    if (!prev && next) samples.value = seedSamples(next, time)
  })
  useIntervalFn(() => {
    if (!now.value) return
    const time = Date.now()
    samples.value = [...samples.value, minuteOf(now.value, time)].slice(-SAMPLES)
    // Nothing used in the last minute: nothing on the page depends on the time.
    if (settling(now.value, at.value)) at.value = time
  }, EVERY_MS)

  return { at, samples }
}
