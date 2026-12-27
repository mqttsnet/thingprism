import type { Account, Login } from './api'
import type { VendorInfo } from './vendors'

/**
 * What an account shows follows its logins, not what its vendor could do: an account signed in only
 * for chat has only the chat button.
 */

type WithLogins = Pick<Account, 'kind' | 'status' | 'logins'>

/** Logins with a button. A key of the gateway has one only when it has to be entered again. */
export function shownLogins(account: WithLogins): Login[] {
  if (account.status === 'paused') return []
  const order = { work: 0, chat: 1, gateway: 2 }
  return account.logins
    .filter((login) => login.use !== 'gateway' || login.status === 'needs_login')
    .sort((a, b) => order[a.use] - order[b.use])
}

/** What the vendor also has, and this account is not signed in for. */
export function missingUses(account: WithLogins, vendor: Pick<VendorInfo, 'work' | 'chat'> | undefined): ('work' | 'chat')[] {
  // An API key is not a person's account: there is nothing to sign in to.
  if (!vendor || account.kind === 'api' || account.status === 'paused') return []
  return (['work', 'chat'] as const).filter((use) => vendor[use] && !account.logins.some((login) => login.use === use))
}
