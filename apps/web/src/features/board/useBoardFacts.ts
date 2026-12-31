import { useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, ref, toValue, watch, type ComputedRef, type MaybeRefOrGetter } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { useAccountContext } from '@/features/accounts/useAccountContext'
import { useVendors } from '@/features/accounts/vendors'
import { useWebViews } from '@/features/chat/api'
import { useGateway, useGatewayToday } from '@/features/gateway/api'
import { useInstances } from '@/features/instances/api'
import { minuteOf, settling } from '@/features/overview/activity'
import { useActivity } from '@/features/overview/useActivity'
import { usePools } from '@/features/pools/api'
import { useUsage, type Days } from '@/features/usage/api'
import { useLiveQueries } from '@/shared/live'

import type { BoardLook } from './content'
import { boardContent, type FreshContent } from './facts'

/** While nobody looks at our window the lists are not asked for by themselves; the board on the desktop is still seen. */
const UNSEEN_MS = 60_000
const MINUTE_STEP_MS = 5000
const LISTS = ['accounts', 'instances', 'pools', 'proxies', 'usage', 'gateway-today'] as const

/**
 * The facts for the board, out of the queries the pages use too: with a page open they are asked for once, and no
 * figure of a vendor is read more often because of it. Null as long as half of them are missing.
 */
export function useBoardFacts(options: { look: MaybeRefOrGetter<Pick<BoardLook, 'items'>>; wanted: MaybeRefOrGetter<boolean> }): ComputedRef<FreshContent | null> {
  const client = useQueryClient()
  const router = useRouter()
  const { workspaceId, has, allowed } = useWorkspace()
  const wanted = computed(() => toValue(options.wanted) && has('accounts'))
  const items = computed(() => toValue(options.look).items)

  const accounts = useAccounts()
  const windows = useInstances()
  const webViews = useWebViews(computed(() => wanted.value && router.hasRoute('chat')))
  const pools = usePools()
  const { context, proxies } = useAccountContext()
  const { vendorIcon, vendorLabel, providerIcon } = useVendors()

  const usage = useUsage(ref<Days>(1), undefined, computed(() => wanted.value && allowed('usage.read')))
  const activity = useActivity(() => undefined, wanted)

  /** Only the card that shows it asks for it. */
  const gate = computed(() => wanted.value && has('gateway') && allowed('gateway.read') && items.value.some((item) => item.kind === 'gate'))
  const gateway = useGateway(gate)
  const requests = useGatewayToday(gate)

  // That a quota was read is told by itself, and no list listens to it.
  useLiveQueries({ on: ['account.quota'], keys: () => [['accounts', workspaceId.value], ['pools', workspaceId.value]] })

  const unseen = setInterval(() => {
    if (!document.hidden || !wanted.value) return
    const old = Date.now() - UNSEEN_MS
    void client.refetchQueries({ type: 'active', predicate: ({ queryKey: [list, id], state }) => id === workspaceId.value && LISTS.includes(list as (typeof LISTS)[number]) && state.dataUpdatedAt < old })
  }, UNSEEN_MS)

  /** The last minute goes on by itself, as long as something was used in it. */
  const at = ref(Date.now())
  watch(activity.now, () => (at.value = Date.now()))
  const minute = setInterval(() => {
    if (activity.now.value && settling(activity.now.value, at.value)) at.value = Date.now()
  }, MINUTE_STEP_MS)
  onScopeDispose(() => [unseen, minute].forEach(clearInterval))

  return computed(() => {
    if (!wanted.value || !accounts.data.value || !windows.data.value || !pools.data.value || !proxies.data.value) return null
    const now = activity.now.value
    const updated = usage.dataUpdatedAt.value
    const hours = requests.data.value
    return boardContent({
      accounts: accounts.data.value,
      byId: accounts.byId.value,
      windows: windows.data.value,
      webViews: webViews.data.value ?? [],
      sources: now?.sources ?? null,
      pools: pools.data.value,
      proxies: proxies.data.value,
      usage: usage.data.value,
      extra: (now?.answers ?? []).filter((a) => a.at > updated).reduce((sum, a) => sum + a.tokens, 0),
      minute: now && minuteOf(now, at.value),
      gateway: hours && gateway.data.value?.enabled ? { today: hours.reduce((sum, n) => sum + n, 0), hours } : null,
      context: context.value,
      icons: { vendor: vendorIcon, vendorName: vendorLabel, tool: providerIcon },
      chosen: new Set(items.value.map((item) => item.of)),
    })
  })
}
