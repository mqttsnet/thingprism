import type { Account } from '@/features/accounts/api'
import { metered } from '@/features/accounts/quota'
import type { UsageRow } from '@/features/usage/api'
import type { Share } from '@/shared/ui/StackMeter.vue'

import type { Pool } from './api'

/** Only API keys: together they have no quota either. */
export const meteredPool = (pool: Pick<Pool, 'members' | 'remaining'>, accounts: ReadonlyMap<string, Account>): boolean =>
  pool.remaining === null && pool.members.length > 0 && pool.members.every((m) => { const account = accounts.get(m.account_id); return !!account && metered(account) })

/** The pool as one bar: each member adds its part of the whole, in the colour of its account. */
export function poolShares(
  pool: Pick<Pool, 'members'>,
  accounts: ReadonlyMap<string, Pick<Account, 'name' | 'color'>>,
  hex: (color: string | undefined) => string,
): Share[] {
  const size = Math.max(1, pool.members.length)
  return [...pool.members]
    .sort((a, b) => a.position - b.position)
    .filter((m) => m.remaining)
    .map((m) => ({
      key: m.account_id,
      label: `${accounts.get(m.account_id)?.name ?? '…'} ${m.remaining}%`,
      size: (m.remaining ?? 0) / size,
      color: hex(accounts.get(m.account_id)?.color),
    }))
}

/** Accounts of the pool whose vendor lets them fill up the quota at once: worth knowing when nothing is left. */
export function resettable(pool: Pick<Pool, 'members' | 'next_account_id'>, accounts: ReadonlyMap<string, Account>): { id: string; name: string; count: number }[] {
  if (pool.next_account_id) return []
  return pool.members.flatMap((m) => {
    const account = accounts.get(m.account_id)
    const count = account?.logins.find((l) => l.account_id === m.account_id)?.quota?.resets?.count ?? 0
    return account && count && !m.paused ? [{ id: account.id, name: account.name, count }] : []
  })
}

export interface LoadShareItem {
  id: string
  name: string
  color: string
  pct: number
  tokens: number
  requests: number
}

/** 7-day actual load distribution across pool members to verify weighted/turn scheduling in practice. */
export function memberLoadShares(
  pool: Pick<Pool, 'members'>,
  usageRows: readonly UsageRow[],
  accounts: ReadonlyMap<string, Pick<Account, 'name' | 'color'>>,
  hex: (color: string | undefined) => string,
): { shares: Share[]; items: LoadShareItem[]; totalTokens: number; totalRequests: number } {
  const byId = new Map<string, UsageRow>()
  for (const row of usageRows) {
    if (row.id) byId.set(row.id, row)
  }
  const raw = [...pool.members]
    .sort((a, b) => a.position - b.position)
    .map((m) => {
      const row = byId.get(m.account_id)
      const acc = accounts.get(m.account_id)
      return {
        id: m.account_id,
        name: acc?.name ?? row?.name ?? '…',
        color: hex(acc?.color),
        tokens: row?.total.total ?? 0,
        requests: row?.requests ?? 0,
      }
    })
  const totalTokens = raw.reduce((sum, r) => sum + r.tokens, 0)
  const totalRequests = raw.reduce((sum, r) => sum + r.requests, 0)
  const useTokens = totalTokens > 0
  const denom = useTokens ? totalTokens : totalRequests
  if (denom <= 0) return { shares: [], items: [], totalTokens: 0, totalRequests: 0 }
  const active = raw.filter((r) => (useTokens ? r.tokens : r.requests) > 0)
  const items: LoadShareItem[] = active.map((r) => ({
    ...r,
    pct: Math.round(((useTokens ? r.tokens : r.requests) / denom) * 100),
  }))
  const shares: Share[] = items.map((item) => ({
    key: item.id,
    label: `${item.name} ${item.pct}%`,
    size: ((useTokens ? item.tokens : item.requests) / denom) * 100,
    color: item.color,
  }))
  return { shares, items, totalTokens, totalRequests }
}
