import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { usePreferences } from '@/app/preferences'
import { useWebViews } from '@/features/chat/api'
import { useInstances } from '@/features/instances/api'
import { accountsInUse } from '@/features/instances/inUse'
import { usePools } from '@/features/pools/api'
import { useProxies } from '@/features/proxies/api'
import { exitOf } from '@/features/proxies/state'
import { useTokensToday } from '@/features/usage/today'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { parsePinned, togglePinned } from '@/shared/lib/pinned'
import { daysLeft, expiryText, sinceText } from '@/shared/lib/time'
import { facts, type CardBlock, type CardFact, type CardModel } from '@/shared/ui/card/types'

import { useAccounts, type Account, type QuotaWindow } from './api'
import { expectedRemaining, isAmount, isStaleQuota, metered, paceText, tightest, windowLabel, windowValue } from './quota'
import { accountHint, accountState, stateText, tableWindows, type StateContext } from './state'
import { isAdded, useVendors, type Provider } from './vendors'

const SOON_DAYS = 7
const TAGS = 2
const OUT_OF_USE: readonly Account['status'][] = ['paused', 'needs_login']

/** What an account's card shows: what is left, where it goes out, who works with it. */
export function useAccountCard({ context, switchDefault }: { context: () => StateContext; switchDefault: (provider: Provider | null) => void }) {
  const preferences = usePreferences()
  const router = useRouter()
  const { shared, byId } = useAccounts()
  const { vendorIcon, vendorLabel, providerById, providerName } = useVendors()
  const proxies = useProxies()
  const pools = usePools()
  const windows = useInstances()
  const webViews = useWebViews(computed(() => router.hasRoute('chat')))
  const today = useTokensToday()

  const pinned = computed(() => parsePinned(preferences.pinnedAccounts))
  const inUse = computed(() => new Map(accountsInUse(windows.data.value ?? [], byId.value, webViews.data.value ?? []).map((entry) => [entry.id, entry])))

  function limits(account: Account): (CardBlock | null)[] {
    if (account.status === 'needs_login') return [{ type: 'words', text: t('accounts.quotaAfterSignIn') }]
    const { lowPercent, now } = context()
    const shown = tableWindows(account)
    const amount = shown.find(isAmount)
    if (metered(account)) return [{ type: 'figure', label: t('quota.meteredToday'), value: formatTokens(today(account) ?? 0), unit: 'token', title: t('quota.meteredHint') }]
    if (!shown.length) return isAdded(account.provider) ? [] : [{ type: 'words', text: t('quota.unknown') }]
    const read = account.kind === 'api' && account.quota?.observed_at ? t('accounts.drawer.readAt', { when: sinceText(account.quota.observed_at, now) }) : ''
    const stale = isStaleQuota(account.quota)
    const measured = shown.filter((w) => !isAmount(w))
    return [
      amount ? { type: 'figure', label: windowLabel(account.provider, amount, 'long'), value: windowValue(amount), title: read || undefined } : null,
      measured.length
        ? {
            type: 'meters',
            items: measured.map((w: QuotaWindow) => ({
              key: w.kind,
              label: windowLabel(account.provider, w, 'long'),
              value: w.remaining ?? null,
              text: windowValue(w),
              until: w.resets_at,
              pace: expectedRemaining(w, now),
              low: lowPercent,
              stale,
              title: [paceText(w, now), read, stale ? t('quota.staleHint') : ''].filter(Boolean).join(' · ') || undefined,
            })),
          }
        : null,
    ]
  }

  function wayOut(account: Account): CardFact | null {
    const proxy = account.proxy_id ? proxies.byId.value.get(account.proxy_id) : undefined
    if (!account.proxy_id) return account.kind === 'api' ? null : { icon: 'globe', text: t('accounts.direct') }
    if (!proxy) return { icon: 'globe', text: proxies.isSuccess.value ? t('accounts.proxyNotShared') : '…' }
    const fine = proxy.state === 'ok'
    return {
      icon: 'globe',
      flag: exitOf(proxy)?.country,
      text: proxy.name,
      more: fine ? (proxy.latency_ms === null ? undefined : t('time.milliseconds', { value: proxy.latency_ms })) : t(`accounts.proxyState.${proxy.state}`),
      warn: proxy.state === 'down' || proxy.state === 'changed',
    }
  }

  return (account: Account): CardModel => {
    const now = context().now
    const state = accountState(account, context())
    const working = inUse.value.get(account.id)
    const left = OUT_OF_USE.includes(account.status) ? null : tightest(account)
    const used = metered(account) ? undefined : today(account)
    const ends = daysLeft(account.expires_on, now)
    const pool = account.pool_id ? pools.byId.value.get(account.pool_id) : undefined
    const count = working?.windows.length ?? 0
    const broken = state.code === 'used_up' || state.code === 'proxy_down'
    return {
      id: account.id,
      icon: vendorIcon(account.vendor_id) ?? 'users',
      title: account.name,
      sub: [vendorLabel(account.vendor_id), accountHint(account, preferences.hideEmails, shared.value)].filter((text) => text && text !== account.name).join(' · '),
      ring: left,
      ringLow: context().lowPercent,
      ringLabel: left === null ? undefined : t('accounts.card.tightest', { percent: left }),
      badges: [
        ...(account.plan ? [{ text: account.plan, kind: 'plan' as const }] : []),
        ...(account.is_default && account.kind === 'tool'
          ? [{ text: t('common.default'), title: t('accounts.clientAuth.openSwitcher', { tool: providerName(account.provider) }), press: () => switchDefault(providerById.value.get(account.provider) ?? null) }]
          : []),
      ],
      pin: pinned.value.has(account.id)
        ? { label: t('accounts.action.unpin'), press: () => (preferences.pinnedAccounts = togglePinned(preferences.pinnedAccounts, account.id)) }
        : undefined,
      blocks: [
        ...limits(account),
        facts(
          wayOut(account),
          count > 0 && { icon: 'window', text: t('accounts.card.windows', { count }) },
          !!working?.chatView && { icon: 'chat', text: t('accounts.card.chatting') },
          !!pool && { icon: 'pool', text: pool.name },
          !!used && { icon: 'chart', text: t('accounts.card.today', { tokens: formatTokens(used) }) },
          ends !== null && ends <= SOON_DAYS && { icon: 'clock', text: expiryText(ends), warn: true },
          account.tags.length > 0 && { icon: 'tag', text: account.tags.slice(0, TAGS).join(' · '), more: account.tags.length > TAGS ? `+${account.tags.length - TAGS}` : undefined, title: account.tags.join(' · ') },
        ),
      ],
      live: !!working && state.code !== 'used_up',
      state: working && state.code === 'ok' ? { tone: 'ok', text: t('accounts.card.inUse'), live: true } : { tone: broken ? 'error' : state.tone, text: stateText(state, account), title: stateText(state, account) },
      tone: state.code === 'paused' || state.code === 'moved' ? 'off' : broken ? 'bad' : state.tone === 'warn' ? 'warn' : undefined,
    }
  }
}
