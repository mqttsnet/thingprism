import { computed } from 'vue'

import { useProxies } from '@/features/proxies/api'
import { useNow } from '@/shared/lib/useNow'

import { useAccounts, useAccountSettings } from './api'
import { needsAttention, type StateContext } from './state'

/** Until the setting is read; the server's own default. */
const LOW_PERCENT = 20

/** What ./state.ts needs to say how an account is doing. */
export function useAccountContext() {
  const proxies = useProxies()
  const settings = useAccountSettings()
  const now = useNow()
  const lowPercent = computed(() => settings.data.value?.low_quota_percent ?? LOW_PERCENT)
  const context = computed<StateContext>(() => ({ proxies: proxies.byId.value, lowPercent: lowPercent.value, now: now.value }))
  return { context, lowPercent, now, proxies }
}

/** Number on the rail: accounts somebody should look at. */
export function useAttentionCount() {
  const accounts = useAccounts()
  const { context } = useAccountContext()
  return computed(() => (accounts.data.value ?? []).filter((a) => needsAttention(a, context.value)).length)
}
