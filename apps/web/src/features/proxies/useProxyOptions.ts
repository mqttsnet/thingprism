import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import type { SelectOption } from '@/shared/ui/SelectField.vue'

import { useProxies, type Proxy } from './api'
import { exitOf, PROXY_TONES } from './state'
import { placeText } from './texts'

/** What somebody needs to tell their proxies apart: where it comes out, whether it works, how fast it is. */
export function proxyOption(proxy: Proxy): SelectOption {
  const exit = exitOf(proxy)
  const state = t(`accounts.proxyState.${proxy.state}`)
  return {
    value: proxy.id,
    label: proxy.name,
    hint: placeText(exit) || undefined,
    ...(exit?.country ? { flag: exit.country } : { icon: 'globe' }),
    tone: PROXY_TONES[proxy.state],
    note: proxy.state === 'ok' && proxy.latency_ms !== null ? `${state} · ${t('time.milliseconds', { value: proxy.latency_ms })}` : state,
    // An account never goes around its proxy, so one that is down would only stop it.
    disabled: proxy.state === 'down' && !proxy.backup_id,
  }
}

/** The ways out an account can be given: none, then every proxy, those that do not work at the end. */
export function useProxyOptions() {
  const proxies = useProxies()
  return computed<SelectOption[]>(() => [
    { value: '', label: t('accounts.direct'), hint: t('accounts.directHint'), icon: 'globe' },
    ...(proxies.data.value ?? []).map(proxyOption).sort((a, b) => Number(!!a.disabled) - Number(!!b.disabled)),
  ])
}
