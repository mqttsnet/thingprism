import type { Account, LoginMethod } from './api'
import { leadWindow } from './quota'

export type AccountLogin = Account['logins'][number]

export interface ClientAuthEntry {
  account: Account
  login: AccountLogin
  /** The work-login account ID to pass to `makeDefault` and `instances.switchTo`. */
  loginAccountId: string
  isDefault: boolean
  ready: boolean
  needsLogin: boolean
  paused: boolean
  remainingPercent: number | null
  method: LoginMethod
}

/** Find the work login matching `providerId` on `account`, if any. */
export function workLoginOf(account: Account, providerId: string): AccountLogin | null {
  return account.logins.find((l) => l.use === 'work' && l.provider === providerId) ?? null
}

/** All authorized client accounts for `providerId`, ordered active-first, ready-first, then highest quota. */
export function clientEntriesFor(providerId: string, accounts: readonly Account[]): ClientAuthEntry[] {
  const rows: ClientAuthEntry[] = []
  for (const account of accounts) {
    const login = workLoginOf(account, providerId)
    if (!login) continue
    const paused = account.status === 'paused' || login.status === 'paused'
    const needsLogin = !paused && (login.status === 'needs_login' || account.status === 'needs_login')
    const ready = !paused && !needsLogin
    const quota = login.quota?.windows?.length ? login.quota : account.quota
    const lead = leadWindow({ quota })
    const remainingPercent = lead?.remaining ?? null
    const isDefault = account.is_default && (account.provider === providerId || login.use === 'work')
    rows.push({
      account,
      login,
      loginAccountId: login.account_id,
      isDefault,
      ready,
      needsLogin,
      paused,
      remainingPercent,
      method: account.login_method,
    })
  }
  return rows.sort((a, b) => {
    if (a.isDefault !== b.isDefault) return a.isDefault ? -1 : 1
    if (a.ready !== b.ready) return a.ready ? -1 : 1
    if (a.needsLogin !== b.needsLogin) return a.needsLogin ? -1 : 1
    const qa = a.remainingPercent ?? -1
    const qb = b.remainingPercent ?? -1
    if (qa !== qb) return qb - qa
    return a.account.name.localeCompare(b.account.name)
  })
}

/** The active authorized account for a client: explicit default if not paused, else first ready entry. */
export function activeClientEntry(entries: readonly ClientAuthEntry[]): ClientAuthEntry | null {
  return entries.find((e) => e.isDefault && !e.paused) ?? entries.find((e) => e.ready) ?? entries[0] ?? null
}
