import { useVendors } from '@/features/accounts/vendors'
import { useAccountColors } from '@/features/accounts/colors'
import { hasText, t } from '@/shared/i18n/text'
import { chime } from '@/shared/native/chime'
import { showNotice } from '@/shared/ui/notices'

import type { Category } from './api'
import { actionText, SIGNS, type CardAction } from './faces'

interface Look {
  /** About an account: the logo of a tool that can do this, so that it is one the person may really see. */
  tool?: string
  /** Colour of the account. */
  color?: string
  /** With the account's name before the vendor's, as for a window. */
  window?: boolean
  left?: number
  actions?: CardAction['do'][]
}

const LOOKS: Record<Category, Look> = {
  waiting: { tool: 'waiting', color: '4', window: true, actions: ['approve'] },
  finished: { tool: 'finished', color: '2', window: true, actions: ['see_result'] },
  quota_low: { tool: 'quota', color: '2', left: 12, actions: ['accept_switch', 'decline_switch'] },
  quota_back: { tool: 'quota', color: '3', left: 100 },
  account_switched: {},
  all_used_up: { actions: ['look'] },
  sign_in_needed: { tool: 'quota', color: '7', actions: ['relogin'] },
  proxy_problem: { actions: ['change_proxy'] },
  computer_lost: { actions: ['look'] },
  temporary_window: { tool: 'finished', color: '2', window: true, actions: ['keep_files'] },
  member_limit: { left: 20 },
  accounts_exported: { actions: ['see_log'] },
  member_joined: {},
  membership: {},
  your_sign_in: {},
  announcement: {},
  system_update: { actions: ['see_update'] },
}

/** 设置 → 通知: one of each kind with invented names, as a real one would look, and nothing behind its buttons. */
export function useSamples() {
  const { providers, vendorIcon, vendorLabel } = useVendors()
  const colorOf = useAccountColors()

  function show(key: Category, loud: boolean) {
    const look = LOOKS[key]
    const word = (part: 'title' | 'whose' | 'text') => {
      const at = `notifications.samples.${key}.${part}`
      return hasText(at) ? t(at) : ''
    }
    const provider = look.tool ? providers.value.find((p) => p.kind === 'tool' && p.supports.includes(look.tool!)) : undefined
    const vendor = provider ? vendorLabel(provider.vendor_id) : ''
    const logo = provider && vendorIcon(provider.vendor_id)
    showNotice({
      id: 'sample',
      title: word('title'),
      whose: look.tool ? [look.window && word('whose'), vendor].filter(Boolean).join(' · ') : word('whose') || undefined,
      text: word('text'),
      ...(logo ? { icon: logo, dot: colorOf(look.color) } : SIGNS[key]),
      left: look.left,
      seconds: 6,
      actions: (look.actions ?? []).map((what, at) => ({ label: actionText({ do: what, name: t('notifications.samples.other') }), main: at === 0 })),
    })
    if (loud) chime()
  }

  return { show }
}
