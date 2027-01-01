import { computed } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { tightest } from '@/features/accounts/quota'
import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { usePools } from '@/features/pools/api'
import { useProxies } from '@/features/proxies/api'
import { exitOf } from '@/features/proxies/state'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { shortPath } from '@/shared/lib/path'
import { untilText } from '@/shared/lib/time'
import { facts, type CardModel } from '@/shared/ui/card'

import type { Instance } from './api'
import { cutOf, isLive, isOpen, STATE_TONES, windowDetail } from './state'

declare module '@/shared/ui/card/types' {
  interface CardKinds {
    window: Instance
  }
}

/** What a work window's card shows: what it does, whether it waits for somebody, and with whom it works. */
export function useWindowCard(now: () => Date) {
  const { openedWith, providerIcon } = useVendors()
  const devices = useDevices()
  const accounts = useAccounts()
  const proxies = useProxies()
  const pools = usePools()
  /** With one computer it goes without saying. */
  const several = computed(() => (devices.data.value?.length ?? 0) > 1)

  return (window: Instance): CardModel => {
    const loginId = window.via === 'gateway' ? null : (window.active_account_id ?? window.account_id ?? (window.pool_id ? pools.byId.value.get(window.pool_id)?.next_account_id : null))
    const account = loginId ? accounts.byId.value.get(loginId) : undefined
    const login = account?.logins.find((l) => l.account_id === loginId)
    const proxyId = window.proxy_id ?? account?.proxy_id
    const proxy = proxyId ? proxies.byId.value.get(proxyId) : undefined
    const cut = cutOf(proxy?.state)
    const held = !!cut && isOpen(window)
    const computer = several.value && window.device_id ? devices.byId.value.get(window.device_id)?.name : undefined
    const detail = windowDetail(window, now(), cut)
    // A reason is a sentence and has a place of its own; how long it runs stands beside the state.
    const told = window.state_reason ? reasonText(window.state_reason) : held ? detail : ''
    const left = login ? tightest({ quota: login.quota }) : null
    return {
      id: window.id,
      icon: providerIcon(window.provider) ?? 'window',
      title: window.theirs ? t('terminal.theirs') : window.name,
      sub: [openedWith(window.provider, window.open_mode), window.space === 'original' && t('windows.originalShort')].filter(Boolean).join(' · '),
      ring: left === null ? null : { left, label: t('accounts.card.tightest', { percent: left }) },
      blocks: [
        told ? { type: 'note', text: told, bad: window.state === 'failed' } : null,
        window.theirs ? { type: 'words', text: t('windows.theirAccount') } : { type: 'slot', name: 'binding' },
        facts(
          window.temporary
            ? { icon: 'folder', text: window.temporary_until ? t('windows.temporary.until', { when: untilText(window.temporary_until, now()) }) : t('windows.temporary.name'), title: window.working_dir }
            : { icon: 'folder', text: shortPath(window.working_dir), title: window.working_dir },
          !!computer && { icon: 'pc', text: computer },
          !!proxy && { icon: 'globe', flag: exitOf(proxy)?.country, text: proxy.name, warn: !!cut },
        ),
      ],
      live: window.state === 'running' && !held,
      state: {
        tone: held ? 'warn' : window.state === 'failed' ? 'error' : STATE_TONES[window.state],
        text: [t(`windows.state.${window.state}`), told ? '' : detail].filter(Boolean).join(' · '),
        title: isOpen(window) && window.verified ? t('windows.verifiedHint') : undefined,
        live: window.state === 'running' && !held,
      },
      tone: window.state === 'failed' ? 'bad' : window.state === 'waiting' || held ? 'warn' : isLive(window) || window.state === 'stopped' ? undefined : 'off',
    }
  }
}
