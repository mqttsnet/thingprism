import type { Account, Login } from '@/features/accounts/api'
import type { WebView } from '@/features/chat/api'

import type { Instance } from './api'
import { isLive } from './state'

/** An account currently in use by live work windows and/or an open chat session, shown in the bottom quota bar. */
export interface AccountInUse {
  id: string
  account: Account
  login: Login
  windows: Instance[]
  chatView?: WebView
}

/** In order: active work windows first, then open chat tabs; deduplicated per account. */
export function accountsInUse(
  windows: readonly Instance[],
  accounts: ReadonlyMap<string, Account>,
  webViews: readonly WebView[] = [],
): AccountInUse[] {
  const found = new Map<string, AccountInUse>()
  for (const window of windows.filter(isLive)) {
    const id = window.active_account_id ?? window.account_id
    const account = id ? accounts.get(id) : undefined
    const login = account?.logins.find((l) => l.account_id === id)
    if (!id || !account || !login) continue
    const entry = found.get(account.id) ?? { id: account.id, account, login, windows: [] }
    entry.windows.push(window)
    found.set(account.id, entry)
  }
  for (const view of webViews) {
    if (view.state !== 'open' && view.state !== 'cut') continue
    const account = accounts.get(view.account_id)
    const login = account?.logins.find((l) => l.account_id === view.account_id)
    if (!account || !login) continue
    const existing = found.get(account.id)
    if (existing) {
      existing.chatView = view
    } else {
      found.set(account.id, { id: account.id, account, login, windows: [], chatView: view })
    }
  }
  return [...found.values()]
}
