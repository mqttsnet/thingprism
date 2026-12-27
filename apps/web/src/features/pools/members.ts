import type { Account } from '@/features/accounts/api'
import { metered } from '@/features/accounts/quota'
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
