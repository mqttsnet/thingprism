import { ref } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { countryName } from '@/shared/icons/flags'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { daysLeft, expiryText } from '@/shared/lib/time'
import { facts, type CardModel } from '@/shared/ui/card'

import { useProxies, type Proxy } from './api'
import { exitOf, isProblem, isWorrying, PROXY_TONES, qualityLevel } from './state'
import { addressText, placeText } from './texts'
import { useProxyActions } from './useProxyActions'

declare module '@/shared/ui/card/types' {
  interface CardKinds {
    proxy: Proxy
  }
}

const SOON_DAYS = 7
/** Below this an address is worth a second look (`isWorrying`). */
const CLEAN = 60
/** A proxy has no logo: its card is in the colour of how it does. */
const TINTS: Record<Proxy['state'], string> = { ok: '#1FA97A', unknown: '#5B8DF0', changed: '#F0A63A', down: '#E2574C' }

/** What a proxy's card shows: where it comes out, how fast, how clean, and who uses it. */
export function useProxyCard(about: () => { now: Date; defaultProxyId?: string | null; checking: boolean; editable: boolean; assign: (proxy: Proxy) => void }) {
  const proxies = useProxies()
  const actions = useProxyActions()
  const { vendorIcon } = useVendors()
  const busy = ref<ReadonlySet<string>>(new Set())

  async function check(proxy: Proxy) {
    busy.value = new Set([...busy.value, proxy.id])
    await actions.check(proxy)
    busy.value = new Set([...busy.value].filter((id) => id !== proxy.id))
  }

  return (proxy: Proxy): CardModel => {
    const { now, defaultProxyId, checking, editable, assign } = about()
    const exit = exitOf(proxy)
    const twin = proxy.same_exit_as ? proxies.byId.value.get(proxy.same_exit_as) : undefined
    const score = proxy.quality?.score ?? null
    const level = score === null ? null : qualityLevel(score)
    const kind = proxy.quality?.type
    const ends = daysLeft(proxy.expires_on, now)
    const looking = checking || busy.value.has(proxy.id) || proxy.state === 'unknown'
    const users = actions.usersOf(proxy)
    return {
      id: proxy.id,
      icon: 'globe',
      flag: exit?.country,
      tint: TINTS[proxy.state],
      title: proxy.name,
      sub: addressText(proxy),
      code: true,
      badges: proxy.id === defaultProxyId ? [{ text: t('proxies.defaultTag') }] : [],
      ring: proxy.state === 'down' ? { left: 0, label: t('proxies.state.down') } : score === null ? null : { left: score, low: CLEAN, label: t('proxies.card.clean', { score }) },
      blocks: [
        {
          type: 'figure',
          label: t('proxies.column.latency'),
          value: proxy.state === 'down' || proxy.latency_ms === null ? '—' : String(proxy.latency_ms),
          unit: proxy.state === 'down' || proxy.latency_ms === null ? undefined : 'ms',
          trend: proxy.history,
          trendKind: 'checks',
        },
        proxy.state === 'changed' && proxy.pending_exit
          ? { type: 'note', text: `${t('proxies.becameTo', { place: countryName(proxy.pending_exit.country) })} · ${t('proxies.wasFrom', { place: countryName(proxy.exit?.country) })}` }
          : proxy.state === 'down' && { type: 'note', bad: true, text: reasonText(proxy.error) || t('proxies.state.down') },
        facts(
          !!placeText(exit) && { icon: 'globe', text: placeText(exit), title: exit?.ip ?? undefined },
          level !== null && { icon: 'star', text: t('proxies.card.clean', { score: score! }), more: kind ? t(`proxies.quality.short.${kind}`) : undefined, warn: isWorrying(level) },
          !!twin && { icon: 'warn', text: t('proxies.sameExit', { name: twin.name }), warn: true },
          ends !== null && ends <= SOON_DAYS && { icon: 'clock', text: expiryText(ends), warn: true },
        ),
        {
          type: 'logos',
          items: users.map((a) => ({ key: a.id, icon: vendorIcon(a.vendor_id) ?? 'users', label: a.name })),
          text: proxy.accounts ? t('proxies.card.users', { count: proxy.accounts }) : t('proxies.idle'),
        },
      ],
      state: looking ? { tone: 'busy', text: t('proxies.checking') } : { tone: proxy.state === 'down' ? 'error' : PROXY_TONES[proxy.state], text: t(`proxies.state.${proxy.state}`) },
      tone: proxy.state === 'down' ? 'bad' : isProblem(proxy) ? 'warn' : undefined,
      actions: editable
        ? [
            proxy.state === 'changed'
              ? { icon: 'check', label: t('proxies.accept'), kind: 'main', press: () => void actions.acceptExit(proxy) }
              : { icon: 'refresh', label: t('proxies.checkOne'), loading: busy.value.has(proxy.id), press: () => void check(proxy) },
            { icon: 'users', label: t('proxies.assign'), press: () => assign(proxy) },
          ]
        : [],
    }
  }
}
