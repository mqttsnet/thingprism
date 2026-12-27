import type { Account } from '@/features/accounts/api'
import type { PickableAccount } from '@/features/accounts/components/AccountPicker.vue'

import type { Pool } from './api'

/** Logins that fit into a pool: of its tool, or every API key when it serves the gateway. */
export function candidates(accounts: readonly Account[], pool: Pick<Pool, 'use' | 'provider'>): PickableAccount[] {
  return accounts.flatMap((account) =>
    account.logins
      .filter((login) => (pool.use === 'gateway' ? login.use === 'gateway' : login.provider === pool.provider))
      .map((login) => ({ id: login.account_id, account })),
  )
}
