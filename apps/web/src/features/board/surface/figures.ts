import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'

import { AUTO, type BoardAccount, type BoardContent, type BoardPool, type BoardProxy, type BoardQuota } from '../content'

/** What stands on the cards, worked out of the facts alone, so that every surface says the same. */

const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

/** How long until `at`: 「40 分钟」, 「2 小时 14 分」, 「5 天」; null once it is over or nearly so. */
export function spanText(at: string, now: Date): string | null {
  const minutes = Math.round((new Date(at).getTime() - now.getTime()) / MINUTE)
  if (!(minutes >= 1)) return null
  if (minutes < 60) return t('time.minutes', { count: minutes })
  const hours = Math.floor(minutes / 60)
  if (hours >= 24) return t('time.days', { count: Math.round(minutes / (24 * 60)) })
  // Far away the minutes only make it restless.
  return minutes % 60 && hours < 10 ? t('time.hoursMinutes', { hours, minutes: minutes % 60 }) : t('time.hours', { count: hours })
}

export function backText(at: string | null, now: Date): string {
  if (!at) return ''
  const span = spanText(at, now)
  return span ? t('board.back', { span }) : t('board.backSoon')
}

/** One large number and its unit, for a card that counts down. */
export function countdown(at: string, now: Date): { value: string; unit: string } {
  const left = Math.max(0, new Date(at).getTime() - now.getTime())
  if (left < 59.5 * MINUTE) return { value: String(Math.round(left / MINUTE)), unit: t('board.reset.minutes') }
  if (left < DAY) return { value: (left / HOUR).toFixed(1).replace(/\.0$/, ''), unit: t('board.reset.hours') }
  return { value: String(Math.round(left / DAY)), unit: t('board.reset.days') }
}

export type Level = 'plain' | 'low' | 'out'

export function levelOf(left: number | null | undefined, low: number): Level {
  if (left == null) return 'plain'
  return left <= 0 ? 'out' : left < low ? 'low' : 'plain'
}

/** `12400000` as 12.4 and M, to set the unit smaller. */
export function tokenParts(count: number): { value: string; unit: string } {
  const [, value, unit] = /^([\d.]+)(\D*)$/.exec(formatTokens(count))!
  return { value: value!, unit: unit! }
}

// ---------------------------------------------------------------- which one

/** The account a card is about: the chosen one, else the one in use, else the first. */
export function accountOf(content: BoardContent, of: string): BoardAccount | undefined {
  const byId = (id: string | undefined) => content.accounts.find((a) => a.id === id)
  return (of === AUTO ? undefined : byId(of)) ?? byId(content.in_use[0]) ?? content.accounts.find((a) => a.state !== 'off')
}

export const poolOf = ({ pools }: BoardContent, of: string): BoardPool | undefined => pools.find((p) => p.id === of) ?? pools[0]

/** Without a choice the proxy of the account in use. */
export function proxyOf(content: BoardContent, of: string): BoardProxy | undefined {
  const { proxies } = content
  const inUse = accountOf(content, AUTO)?.proxy
  return proxies.find((p) => p.id === of) ?? proxies.find((p) => p.id === inUse) ?? proxies[0]
}

/** Accounts side by side: whoever turned one off does not want to see it. */
export const comparable = ({ accounts }: BoardContent) => accounts.filter((a) => a.state !== 'off')

// ---------------------------------------------------------------- what is said of an account

export interface Standing {
  /** Percent for a ring or a bar; null: nothing to measure. */
  left: number | null
  /** The number people read, and its unit. */
  value: string
  unit: string
  level: Level
  /** The line below. `pressing`: somebody should look at it. */
  note: string
  pressing: boolean
}

const NOTHING = '—'

/**
 * The quota that decides: the one that runs out first, or a longer one once little is left of that. A full five
 * hours help nobody whose week is used up.
 */
export function decisive({ quotas }: Pick<BoardAccount, 'quotas'>, low: number): BoardQuota | undefined {
  const tightest = quotas.reduce<BoardQuota | undefined>((least, quota) => (!least || quota.left < least.left ? quota : least), undefined)
  return tightest && levelOf(tightest.left, low) !== 'plain' ? tightest : quotas[0]
}

/** What an account has left and what there is to say about it. Unknown stays unknown: it is never 0. */
export function standingOf(account: BoardAccount, low: number, now: Date): Standing {
  const lead = decisive(account, low)
  const number = figureOf(account, lead)
  const level = account.state === 'out' ? 'out' : levelOf(lead?.left, low)
  const base = { ...number, left: lead?.left ?? null, level }
  if (account.state === 'signin') return { ...base, note: t('board.signin'), pressing: true }
  if (account.state === 'held') return { ...base, note: t('board.held'), pressing: true }
  if (account.state === 'off') return { ...base, note: t('board.offNow'), pressing: false }
  // Once little is left, people ask when there will be more.
  const back = account.state === 'out' ? (account.back_at ?? lead?.resets_at) : level === 'low' ? lead?.resets_at : null
  if (back) return { ...base, note: backText(back, now), pressing: true }
  if (lead) return { ...base, note: lead.title, pressing: false }
  if (account.amount !== null) return { ...base, note: t('board.balance'), pressing: false }
  if (account.used_today !== null) return { ...base, note: t('board.usedToday'), pressing: false }
  return { ...base, note: t('board.unknown'), pressing: false }
}

function figureOf(account: BoardAccount, lead: BoardQuota | undefined): { value: string; unit: string } {
  if (lead) return { value: String(Math.round(lead.left)), unit: '%' }
  if (account.amount !== null) return { value: account.amount, unit: '' }
  return account.used_today === null ? { value: NOTHING, unit: '' } : tokenParts(account.used_today)
}

/** Whose quota comes back next. A full one has nothing to wait for. */
export function nextReset(content: BoardContent, now: Date): { account: BoardAccount; at: string } | null {
  const waiting = comparable(content)
    .filter((a) => a.state !== 'signin')
    .flatMap((account) => {
      const lead = account.quotas[0]
      const at = account.state === 'out' ? (account.back_at ?? lead?.resets_at) : lead && lead.left < 100 ? lead.resets_at : null
      return at && new Date(at) > now ? [{ account, at }] : []
    })
    .sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime())
  return waiting[0] ?? null
}

/** How many of one's windows are in use, wait and are idle. */
export function countWindows({ windows }: BoardContent) {
  const of = (state: 'busy' | 'waiting' | 'idle') => windows.filter((w) => w.state === state).length
  return { open: windows.length, busy: of('busy'), waiting: of('waiting'), idle: of('idle') }
}
