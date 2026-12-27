import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'

import { useAccountApi } from './api'

/**
 * Official tools that are signed in on a computer already, as those tools say themselves. Adding one leaves it
 * as it is. `everyMs`: look again while nothing was found, for a computer that has only just started.
 */
export function useExistingSignIns(everyMs: () => number | false = () => false) {
  const api = useAccountApi()
  const found = useQuery({
    queryKey: ['existing-sign-ins'],
    queryFn: api.existingSignIns,
    gcTime: 0,
    retry: false,
    refetchInterval: (query) => (query.state.data?.length ? false : everyMs()),
  })
  /** Those that are not in the list yet. */
  const fresh = computed(() => (found.data.value ?? []).filter((item) => !item.account_id))
  const busy = ref(false)

  /** Answers how many were added. */
  async function add(items: readonly { provider: string; device_id: string }[]): Promise<number> {
    busy.value = true
    let count = 0
    // One after the other: each reads the tool's own files on the computer.
    for (const { provider, device_id } of items) {
      if (await attempt(api.startSignIn({ provider, device_id, method: 'existing', name: '' }), t('signIn.failed'))) count += 1
    }
    busy.value = false
    api.changed()
    return count
  }

  return { found, fresh, busy, add }
}
