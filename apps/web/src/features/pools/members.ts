import type { Account } from '@/features/accounts/api'
import type { Share } from '@/shared/ui/StackMeter.vue'

import type { Pool } from './api'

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
