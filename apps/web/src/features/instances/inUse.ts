import type { Account, Login } from '@/features/accounts/api'

import type { Instance } from './api'
import { isLive } from './state'

/** An account with open windows: what the quota bar at the foot of the window shows. */
export interface AccountInUse {
  id: string
  account: Account
  login: Login
  windows: Instance[]
}

/** In the order the windows were opened; an account that is not in the list any more is left out. */
export function accountsInUse(windows: readonly Instance[], accounts: ReadonlyMap<string, Account>): AccountInUse[] {
  const found = new Map<string, AccountInUse>()
  for (const window of windows.filter(isLive)) {
    const id = window.active_account_id ?? window.account_id
    const account = id ? accounts.get(id) : undefined
    const login = account?.logins.find((l) => l.account_id === id)
    if (!id || !account || !login) continue
    const entry = found.get(id) ?? { id, account, login, windows: [] }
    entry.windows.push(window)
    found.set(id, entry)
  }
  return [...found.values()]
}
