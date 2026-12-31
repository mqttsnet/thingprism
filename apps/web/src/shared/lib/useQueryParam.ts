import { computed, type WritableComputedRef } from 'vue'
import { useRoute, useRouter, type Router } from 'vue-router'

interface PendingBatch {
  updates: Map<string, string | undefined>
  scheduled: boolean
}

const batches = new WeakMap<Router, PendingBatch>()

/**
 * A piece of page state kept in the address (`?id=…`, `?tab=…`), so it survives a reload and other
 * pages can link to it. Changing it does not add to the history: Back leaves the page.
 * Multiple params changed in the same tick are merged into one `router.replace`, so updating one
 * never cancels another.
 */
export function useQueryParam<T extends string = string>(name: string): WritableComputedRef<T | null> {
  const route = useRoute()
  const router = useRouter()

  function flush(batch: PendingBatch) {
    batch.scheduled = false
    const current = router.currentRoute?.value ?? route
    const next: Record<string, unknown> = { ...current.query }
    let changed = false
    for (const [key, value] of batch.updates) {
      const prev = current.query[key]
      if (value === undefined) {
        if (key in next) {
          delete next[key]
          changed = true
        }
      } else if (prev !== value) {
        next[key] = value
        changed = true
      }
    }
    batch.updates.clear()
    if (changed) void router.replace({ query: next as typeof route.query, hash: current.hash })
  }

  return computed({
    get: () => {
      const value = route.query[name]
      return typeof value === 'string' && value ? (value as T) : null
    },
    set: (value) => {
      let batch = batches.get(router)
      if (!batch) {
        batch = { updates: new Map(), scheduled: false }
        batches.set(router, batch)
      }
      batch.updates.set(name, value ?? undefined)
      if (!batch.scheduled) {
        batch.scheduled = true
        queueMicrotask(() => flush(batch))
      }
    },
  })
}
