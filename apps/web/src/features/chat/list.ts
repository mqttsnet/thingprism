import type { Account, Login } from '@/features/accounts/api'
import type { VendorInfo } from '@/features/accounts/vendors'

/** One line of the list: an account with a login on its vendor's website. */
export interface ChatRow {
  account: Account
  login: Login
}

export interface ChatGroup {
  vendor: Pick<VendorInfo, 'id' | 'name' | 'icon'>
  rows: ChatRow[]
}

/**
 * Every account that can chat, by vendor in the vendors' own order. An account signed in for work only
 * is not here: the list is about what can be opened, and 账号 offers the rest.
 */
export function chatGroups(accounts: readonly Account[], vendors: readonly Pick<VendorInfo, 'id' | 'name' | 'icon'>[]): ChatGroup[] {
  const rows = accounts.flatMap((account): (ChatRow & { vendorId: string })[] => {
    const login = account.status === 'paused' ? undefined : account.logins.find((l) => l.use === 'chat')
    return login ? [{ account, login, vendorId: account.vendor_id }] : []
  })
  return vendors
    .map((vendor) => ({ vendor, rows: rows.filter((r) => r.vendorId === vendor.id).map(({ account, login }) => ({ account, login })) }))
    .filter((group) => group.rows.length > 0)
}

/** In the order they are seen, folded ones included: ⌘1 is the same account whether its group is open or not. */
export const inOrder = (groups: readonly ChatGroup[]): ChatRow[] => groups.flatMap((g) => g.rows)

/** The row a page address, or the last choice, is about: any login of the account names it. */
export function findRow(rows: readonly ChatRow[], id: string | null | undefined): ChatRow | undefined {
  return id ? rows.find((r) => r.account.id === id || r.account.logins.some((l) => l.account_id === id)) : undefined
}

/** ⌘1 to ⌘9, or Ctrl on the others. */
export function shortcutIndex(event: Pick<KeyboardEvent, 'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey' | 'key'>): number | null {
  if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey || !/^[1-9]$/.test(event.key)) return null
  return Number(event.key) - 1
}

export type ChatShortcut =
  | { kind: 'accountIndex'; index: number }
  | { kind: 'tabDelta'; delta: 1 | -1 }
  | { kind: 'closeTab' }
  | { kind: 'nav'; action: 'back' | 'forward' }

/** Browser-style keyboard shortcuts on the Chat page (tabs, back/forward, ⌘1..9). */
export function chatShortcut(
  event: Pick<KeyboardEvent, 'metaKey' | 'ctrlKey' | 'altKey' | 'shiftKey' | 'key'>,
  { inDesktop = false } = {},
): ChatShortcut | null {
  const index = shortcutIndex(event)
  if (index !== null) return { kind: 'accountIndex', index }
  if (event.ctrlKey && !event.metaKey && !event.altKey && event.key === 'Tab') {
    return { kind: 'tabDelta', delta: event.shiftKey ? -1 : 1 }
  }
  const mod = event.metaKey || event.ctrlKey
  if ((event.altKey && !mod && !event.shiftKey && event.key === 'ArrowLeft') || (mod && !event.altKey && !event.shiftKey && event.key === '[')) {
    return { kind: 'nav', action: 'back' }
  }
  if ((event.altKey && !mod && !event.shiftKey && event.key === 'ArrowRight') || (mod && !event.altKey && !event.shiftKey && event.key === ']')) {
    return { kind: 'nav', action: 'forward' }
  }
  const lower = event.key.toLowerCase()
  if ((event.altKey && !mod && !event.shiftKey && lower === 'w') || (inDesktop && mod && !event.altKey && !event.shiftKey && lower === 'w')) {
    return { kind: 'closeTab' }
  }
  return null
}

/** Move `fromId` to the position currently occupied by `toId`, preserving every other tab's relative order. */
export function reorderTabIds(order: readonly string[], fromId: string, toId: string): string[] {
  if (fromId === toId) return [...order]
  const from = order.indexOf(fromId)
  const to = order.indexOf(toId)
  if (from < 0 || to < 0) return [...order]
  const next = [...order]
  const [moved] = next.splice(from, 1)
  next.splice(to, 0, moved!)
  return next
}

/** The letter on an account's coloured disc. A name that starts with its vendor says nothing by its first letter. */
export function initial(name: string, vendor: string): string {
  const rest = name.toLowerCase().startsWith(vendor.toLowerCase()) ? name.slice(vendor.length).trim() : name.trim()
  return ([...(rest || name.trim())][0] ?? '?').toUpperCase()
}
