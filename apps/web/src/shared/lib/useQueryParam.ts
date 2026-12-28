import { computed, type WritableComputedRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'

/**
 * A piece of page state kept in the address (`?id=…`, `?tab=…`), so it survives a reload and other
 * pages can link to it. Changing it does not add to the history: Back leaves the page.
 */
export function useQueryParam<T extends string = string>(name: string): WritableComputedRef<T | null> {
  const route = useRoute()
  const router = useRouter()
  return computed({
    get: () => {
      const value = route.query[name]
      return typeof value === 'string' && value ? (value as T) : null
    },
    set: (value) => void router.replace({ query: { ...route.query, [name]: value ?? undefined }, hash: route.hash }),
  })
}
