import type { Account } from './api'
import { leadWindow, tightest } from './quota'
import { needsAttention, usable, type StateContext } from './state'

export type AccountStatusFilter = '' | 'ok' | 'cooling' | 'attention' | 'unpooled' | 'paused'
export type AccountSort = 'default' | 'quota_desc' | 'reset_asc' | 'attention_first' | 'recent'

/** Which accounts a list shows. */
export interface AccountFilter {
  /** Vendor id; empty for all. */
  vendor: string
  status: AccountStatusFilter
  /** Tag name; empty for all. */
  tag: string
  query: string
}

export const NO_FILTER: AccountFilter = { vendor: '', status: '', tag: '', query: '' }

export function isCooling(account: Pick<Account, 'cooldown_until' | 'resting_models'>, now: Date): boolean {
  const nowMs = now.getTime()
  return (
    (!!account.cooldown_until && new Date(account.cooldown_until).getTime() > nowMs) ||
    (account.resting_models?.length ?? 0) > 0
  )
}

/** `names`: what the vendor and its tools are called, so 「codex」 finds an OpenAI account. */
export function matchesFilter(account: Account, filter: AccountFilter, context: StateContext, names: readonly string[] = []): boolean {
  if (filter.vendor && account.vendor_id !== filter.vendor) return false
  if (filter.tag && !account.tags.includes(filter.tag)) return false
  if (filter.status === 'ok' && !usable(account, context)) return false
  if (filter.status === 'cooling' && !isCooling(account, context.now)) return false
  if (filter.status === 'attention' && !needsAttention(account, context)) return false
  if (filter.status === 'unpooled' && account.pool_id !== null) return false
  if (filter.status === 'paused' && account.status !== 'paused') return false
  const words = filter.query.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return true
  const text = [account.name, account.email, account.note, ...account.tags, ...names].join(' ').toLowerCase()
  return words.every((word) => text.includes(word))
}

function resetTimestamp(account: Account): number {
  const ts = leadWindow(account)?.resets_at
  return ts ? new Date(ts).getTime() : Number.POSITIVE_INFINITY
}

function lastUsedTimestamp(account: Account): number {
  return account.last_used_at ? new Date(account.last_used_at).getTime() : 0
}

/** Stable sort over filtered accounts; unknown quotas and missing timestamps settle at the end. */
export function sortAccounts(accounts: readonly Account[], sort: AccountSort, context: StateContext): Account[] {
  if (sort === 'default') return [...accounts]
  return [...accounts].sort((a, b) => {
    if (sort === 'quota_desc') {
      const qa = tightest(a)
      const qb = tightest(b)
      if (qa === null && qb === null) return 0
      if (qa === null) return 1
      if (qb === null) return -1
      return qb - qa
    }
    if (sort === 'reset_asc') {
      return resetTimestamp(a) - resetTimestamp(b)
    }
    if (sort === 'attention_first') {
      const pa = Number(needsAttention(a, context)) * 2 + Number(isCooling(a, context.now))
      const pb = Number(needsAttention(b, context)) * 2 + Number(isCooling(b, context.now))
      return pb - pa
    }
    if (sort === 'recent') {
      return lastUsedTimestamp(b) - lastUsedTimestamp(a)
    }
    return 0
  })
}
