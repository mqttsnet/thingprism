import type { Account } from '@/features/accounts/api'
import { hue } from '@/app/theme'
import type { Share } from '@/shared/ui/StackMeter.vue'

import type { Pool, PoolMember } from './api'

/** A member keeps its colour in every bar of the pool: that of its place. */
export const memberHue = (member: Pick<PoolMember, 'position'>) => hue(member.position)

/** The pool as one bar: each member adds its part of the whole. */
export function poolShares(pool: Pick<Pool, 'members'>, accounts: ReadonlyMap<string, Pick<Account, 'name'>>): Share[] {
  const size = Math.max(1, pool.members.length)
  return [...pool.members]
    .sort((a, b) => a.position - b.position)
    .filter((m) => m.remaining)
    .map((m) => ({
      key: m.account_id,
      label: `${accounts.get(m.account_id)?.name ?? '…'} ${m.remaining}%`,
      size: (m.remaining ?? 0) / size,
      color: memberHue(m),
    }))
}
