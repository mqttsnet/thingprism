import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { maskEmail } from '@/shared/lib/email'
import { remember } from '@/shared/lib/remember'
import { daysLeft } from '@/shared/lib/time'
import { levelColor } from '@/shared/ui/levels'
import type { Tone } from '@/shared/ui/StatusDot.vue'

import type { Account } from './api'
import { mainWindows, tightest } from './quota'
import { isAdded } from './vendors'

/** How an account is doing, worked out from everything known about it, in one place for all pages. */
export interface AccountState {
  code: 'ok' | 'inside' | 'paused' | 'moved' | 'needs_login' | 'proxy_down' | 'proxy_gone' | 'exit_changed' | 'cooldown' | 'used_up' | 'low' | 'unknown'
  tone: Tone
  /** Minutes until it can be used again. */
  minutes?: number
}

/** What this needs to know about a proxy. */
export interface ProxyState {
  state: 'ok' | 'down' | 'changed' | 'unknown'
}

export interface StateContext {
  proxies: ReadonlyMap<string, ProxyState>
  /** Below this the account counts as nearly used up (a workspace setting). */
  lowPercent: number
  now: Date
}

/** Why an account has no sign-in here although nobody lost it. */
const ON_THE_MOVE = new Set(['signed_in_elsewhere', 'moving_away', 'moving_back'])

/** Warn about a subscription this many days before it ends. */
export const EXPIRY_WARN_DAYS = 3

export function accountState(account: Account, { proxies, lowPercent, now }: StateContext): AccountState {
  if (account.status === 'paused') return { code: 'paused', tone: 'off' }
  // Its sign-in was taken to another computer on purpose, or is about to be: nothing here waits for anybody.
  if (ON_THE_MOVE.has(account.status_reason?.code ?? '')) return { code: 'moved', tone: 'off' }
  if (account.status === 'needs_login') return { code: 'needs_login', tone: 'warn' }
  // An admin took its proxy back. Nothing starts until its person chooses another one.
  if (account.status_reason?.code === 'proxy_not_shared') return { code: 'proxy_gone', tone: 'warn' }
  const proxy = account.proxy_id ? proxies.get(account.proxy_id) : undefined
  if (proxy?.state === 'down') return { code: 'proxy_down', tone: 'warn' }
  if (proxy?.state === 'changed') return { code: 'exit_changed', tone: 'warn' }
  const cooling = account.cooldown_until ? new Date(account.cooldown_until).getTime() - now.getTime() : 0
  if (cooling > 0) return { code: 'cooldown', tone: 'warn', minutes: Math.ceil(cooling / 60_000) }
  const left = tightest(account)
  if (left === 0) return { code: 'used_up', tone: 'warn' }
  if (left !== null && left < lowPercent) return { code: 'low', tone: 'warn' }
  // Whether somebody is signed in to an added tool can only be seen in the tool itself.
  if (account.status === 'unknown' && isAdded(account.provider)) return { code: 'inside', tone: 'off' }
  if (account.status === 'unknown') return { code: 'unknown', tone: 'off' }
  return { code: 'ok', tone: 'ok' }
}

export function stateText(state: AccountState, account?: Pick<Account, 'status_reason'>): string {
  if ((state.code === 'unknown' || state.code === 'moved') && account?.status_reason) return reasonText(account.status_reason)
  return t(`accountState.${state.code}`, { count: state.minutes ?? 0 })
}

export function expiresSoon(account: Pick<Account, 'expires_on'>, now: Date): boolean {
  const days = daysLeft(account.expires_on, now)
  return days !== null && days <= EXPIRY_WARN_DAYS
}

const PRESSING: readonly AccountState['code'][] = ['needs_login', 'proxy_down', 'proxy_gone', 'exit_changed', 'used_up', 'low']

/** Whether somebody should look at it: the number on the rail and the filter 需处理. */
export function needsAttention(account: Account, context: StateContext): boolean {
  const { code } = accountState(account, context)
  if (code === 'paused' || code === 'moved') return false
  return PRESSING.includes(code) || expiresSoon(account, context.now)
}

/** Whether work could start with it right now. */
export function usable(account: Account, context: StateContext): boolean {
  const { code } = accountState(account, context)
  return code === 'ok' || code === 'inside'
}

/** Colour of an account's quota bars: grey when it is out of use, orange when little is left, red at nothing. */
export function meterColor(account: Pick<Account, 'status'>, remaining: number | null, lowPercent: number): string {
  if (account.status === 'paused' || account.status === 'needs_login') return 'var(--tp-text-faint)'
  return levelColor(remaining, { low: lowPercent })
}

type Addressed = Pick<Account, 'id' | 'email' | 'vendor_id'>
/**
 * The accounts that have their address in common with another one at the same vendor: one person's own plan and
 * their seat in a company. Only they need more than the address to be told apart.
 */
export const shareAddress = remember((accounts: readonly Addressed[] | undefined): ReadonlySet<string> => {
  const byAddress = new Map<string, string[]>()
  for (const { id, email, vendor_id } of accounts ?? []) {
    if (!email) continue
    const address = `${vendor_id} ${email.toLowerCase()}`
    byAddress.set(address, [...(byAddress.get(address) ?? []), id])
  }
  return new Set([...byAddress.values()].filter((ids) => ids.length > 1).flat())
})

/** What the vendor calls the workspace it is signed in to, or the plan, where the address does not say who it is. */
export function apartText(account: Pick<Account, 'id' | 'vendor_workspace' | 'plan'>, shared: ReadonlySet<string>): string {
  return shared.has(account.id) ? account.vendor_workspace || account.plan || '' : ''
}

/** The line under an account's name: its e-mail or the end of its key. What tells it apart comes first: the end is cut off where there is little room. */
export function accountHint(
  account: Pick<Account, 'id' | 'email' | 'key_hint' | 'vendor_workspace' | 'plan'>,
  hideEmail: boolean,
  shared: ReadonlySet<string> = new Set(),
): string {
  if (!account.email) return account.key_hint ?? ''
  return [apartText(account, shared), hideEmail ? maskEmail(account.email) : account.email].filter(Boolean).join(' · ')
}

/** Windows as shown in a table: two at most. Extra credit beside a real window has no bar of its own. */
export function tableWindows(account: Pick<Account, 'quota'>) {
  const windows = mainWindows(account)
  const measured = windows.filter((w) => w.kind !== 'credits' || w.remaining != null)
  return (measured.length ? measured : windows).slice(0, 2)
}
