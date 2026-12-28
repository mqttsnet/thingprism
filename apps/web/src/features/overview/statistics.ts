import type { Account } from '@/features/accounts/api'
import { leadWindow } from '@/features/accounts/quota'
import type { Usage, UsagePoint } from '@/features/usage/api'

/** The statistics of the overview, worked out of what the pages behind them show too. */

/** Today against yesterday at the same time; null when there is nothing to compare with. */
export function comparison(today: number, before: Usage['before']): { kind: 'more' | 'less' | 'same' | 'times'; value: number } | null {
  const then = before?.total.total
  if (!then) return null
  if (today >= then * 3) return { kind: 'times', value: Math.round(today / then) }
  const percent = Math.round(((today - then) / then) * 100)
  if (percent === 0) return { kind: 'same', value: 0 }
  return { kind: percent > 0 ? 'more' : 'less', value: Math.abs(percent) }
}

export interface Hour {
  hour: number
  tokens: number
  /** Percent of the busiest hour; a little for any that is not empty. */
  height: number
  state: 'past' | 'now' | 'ahead'
}
const LEAST = 4

/** The 24 hours of today. `extra` are tokens heard of since the server was asked. */
export function hoursOf(points: readonly UsagePoint[], extra: number): Hour[] {
  const tokens = points.map((p, i) => p.total.total + (i === points.length - 1 ? extra : 0))
  const most = Math.max(...tokens, 1)
  return Array.from({ length: 24 }, (_, hour) => {
    const value = tokens[hour] ?? 0
    const state = hour >= tokens.length ? 'ahead' : hour === tokens.length - 1 ? 'now' : 'past'
    return { hour, tokens: value, state, height: value ? Math.max(LEAST, (value / most) * 100) : 0 }
  })
}

export const busiest = (hours: readonly Hour[]): Hour | undefined =>
  hours.reduce<Hour | undefined>((best, h) => (h.tokens > (best?.tokens ?? 0) ? h : best), undefined)

/** Accounts whose quota comes back next, the soonest first. Full ones have nothing to wait for. */
export function nextResets(accounts: readonly Account[], now: Date, most: number): { account: Account; at: string }[] {
  return accounts
    .filter((a) => a.status !== 'paused' && a.status !== 'needs_login')
    .flatMap((account) => {
      const window = leadWindow(account)
      const soon = window?.resets_at && window.remaining != null && window.remaining < 100 && new Date(window.resets_at) > now
      return soon ? [{ account, at: window.resets_at! }] : []
    })
    .sort((a, b) => a.at.localeCompare(b.at))
    .slice(0, most)
}

/** Why there is no next reset: every quota is full, or nobody knows. Unknown is never called full. */
export function withoutResets(accounts: readonly Account[]): 'full' | 'unknown' {
  const known = accounts.flatMap((a) => leadWindow(a)?.remaining ?? [])
  return known.length > 0 && known.every((left) => left === 100) ? 'full' : 'unknown'
}

/** A small curve of numbers as a path, the last one at the right end. */
export function curvePath(values: readonly number[], width: number, height: number, room: number): string {
  if (values.length < 2) return ''
  const most = Math.max(...values, 1)
  const step = width / (room - 1)
  const from = width - step * (values.length - 1)
  return values.map((v, i) => `${i ? 'L' : 'M'}${(from + i * step).toFixed(1)} ${(height - 3 - (v / most) * (height - 6)).toFixed(1)}`).join('')
}
