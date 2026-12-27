import { accountHex, SLOTS } from '@/app/accountColors'
import { useLook } from '@/app/look'
import { t } from '@/shared/i18n/text'

import type { Account } from './api'

type Coloured = Pick<Account, 'color'>

/** The colour a new account starts with: of the eight, the one the fewest accounts have. */
export function nextColor(accounts: readonly Coloured[]): string {
  const uses = (slot: string) => accounts.filter((a) => a.color === slot).length
  return SLOTS.reduce((best, slot) => (uses(slot) < uses(best) ? slot : best), SLOTS[0] as string)
}

/** What a colour is called: one of the eight by its name, any other is one's own. */
export function colorName(color: string): string {
  return (SLOTS as readonly string[]).includes(color) ? t(`accounts.color.names.${color}`) : t('accounts.color.own')
}

/** Colours as they are seen in the theme that is on. */
export function useAccountColors() {
  const look = useLook()
  return (color: string | null | undefined) => accountHex(color, look.dark)
}
