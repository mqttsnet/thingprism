import type { ProxyExit } from '@/features/proxies/api'
import { computerLanguage, computerZone, zoneOffset } from '@/shared/lib/region'

import type { Account } from './api'

/**
 * Time zone and language of an account's own windows. Each is either automatic (as the proxy's exit
 * says), that of the computer, or chosen; the server keeps null, `device` or the value.
 */
export const COMPUTER = 'device'

export type How = 'auto' | 'system' | 'manual'

export interface Resolved {
  value: string
  how: How
}

function resolve(chosen: string | null, automatic: string | null | undefined, computer: string): Resolved {
  if (chosen === COMPUTER) return { value: computer, how: 'system' }
  if (chosen) return { value: chosen, how: 'manual' }
  return { value: automatic ?? computer, how: 'auto' }
}

type Exit = Pick<ProxyExit, 'timezone' | 'locale'> | null | undefined

export const timezoneOf = (account: Pick<Account, 'timezone'>, exit: Exit) => resolve(account.timezone, exit?.timezone, computerZone())
export const localeOf = (account: Pick<Account, 'locale'>, exit: Exit) => resolve(account.locale, exit?.locale, computerLanguage())

/** Hours between a chosen zone and the one at the proxy's exit; 0 when they agree or none is known. */
export function zoneGap(zone: string, exit: Exit, now: Date): number {
  if (!exit?.timezone) return 0
  const [chosen, there] = [zoneOffset(zone, now), zoneOffset(exit.timezone, now)]
  return chosen === null || there === null ? 0 : Math.round((Math.abs(chosen - there) / 60) * 10) / 10
}
