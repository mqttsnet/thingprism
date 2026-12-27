import type { Account } from '@/features/accounts/api'
import type { Tone } from '@/shared/ui/StatusDot.vue'

import type { Proxy, ProxyExit } from './api'

/** What the numbers of a proxy mean. */

export type QualityLevel = 'clean' | 'fine' | 'fair' | 'risky'

export function qualityLevel(score: number): QualityLevel {
  if (score >= 80) return 'clean'
  if (score >= 60) return 'fine'
  return score >= 40 ? 'fair' : 'risky'
}
export const isWorrying = (level: QualityLevel) => level === 'fair' || level === 'risky'

export const PROXY_TONES: Record<Proxy['state'], Tone> = { ok: 'ok', down: 'warn', changed: 'warn', unknown: 'busy' }

/** Where it leads now: a changed address counts as soon as it is seen. */
export const exitOf = (proxy: Pick<Proxy, 'exit' | 'pending_exit'>): ProxyExit | null => proxy.pending_exit ?? proxy.exit

/** Average of the checks that worked, and how many did; null before the first check. */
export function historyStats(history: readonly number[]): { average: number | null; success: number } | null {
  if (!history.length) return null
  const worked = history.filter((ms) => ms > 0)
  return {
    average: worked.length ? Math.round(worked.reduce((sum, ms) => sum + ms, 0) / worked.length) : null,
    success: Math.round((worked.length / history.length) * 100),
  }
}

/** More accounts than this behind one address look like one person with many accounts. */
const MANY = 2

/** The proxy most accounts share, when that are too many; accounts that are off do not count. */
export function crowded(proxies: readonly Proxy[], accounts: readonly Account[]): { proxy: Proxy; count: number } | null {
  const counts = new Map<string, number>()
  for (const a of accounts) if (a.proxy_id && a.status !== 'paused') counts.set(a.proxy_id, (counts.get(a.proxy_id) ?? 0) + 1)
  return (
    proxies
      .map((proxy) => ({ proxy, count: counts.get(proxy.id) ?? 0 }))
      .filter((x) => x.count > MANY)
      .sort((a, b) => b.count - a.count)[0] ?? null
  )
}

/** Countries in the list with how many proxies each has, in the order they first appear. */
export function countriesOf(proxies: readonly Proxy[]): { country: string; count: number }[] {
  const counts = new Map<string, number>()
  for (const p of proxies) {
    const country = exitOf(p)?.country
    if (country) counts.set(country, (counts.get(country) ?? 0) + 1)
  }
  return [...counts].map(([country, count]) => ({ country, count }))
}

/** Which proxies could take over from one: the same country first, then the fastest. */
export function substitutes(proxies: readonly Proxy[], from: Proxy): Proxy[] {
  const country = from.exit?.country
  const same = (p: Proxy) => Number(!!country && p.exit?.country === country)
  return proxies
    .filter((p) => p.id !== from.id && p.state === 'ok')
    .sort((a, b) => same(b) - same(a) || (a.latency_ms ?? Infinity) - (b.latency_ms ?? Infinity))
}
