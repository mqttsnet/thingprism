import type { Account } from './api'
import { needsAttention, type StateContext } from './state'

/** Which accounts a list shows. */
export interface AccountFilter {
  /** Vendor id; empty for all. */
  vendor: string
  status: '' | 'attention' | 'paused'
  query: string
}

export const NO_FILTER: AccountFilter = { vendor: '', status: '', query: '' }

/** `names`: what the vendor and its tools are called, so 「codex」 finds an OpenAI account. */
export function matchesFilter(account: Account, filter: AccountFilter, context: StateContext, names: readonly string[] = []): boolean {
  if (filter.vendor && account.vendor_id !== filter.vendor) return false
  if (filter.status === 'attention' && !needsAttention(account, context)) return false
  if (filter.status === 'paused' && account.status !== 'paused') return false
  const words = filter.query.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return true
  const text = [account.name, account.email, account.note, ...account.tags, ...names].join(' ').toLowerCase()
  return words.every((word) => text.includes(word))
}
