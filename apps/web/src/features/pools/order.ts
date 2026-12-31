import { moved } from '@/shared/motion/gesture'

import type { PoolMember, PoolMemberIn } from './api'

/**
 * The members of a pool as they are listed: the ones used first, a line, and the backups below it.
 * Moving a row over the line is how a member becomes a backup, so the line takes a place of its own.
 */
export type OrderRow = { kind: 'member'; member: PoolMember } | { kind: 'line' }

const LINE: OrderRow = { kind: 'line' }

export function orderRows(members: readonly PoolMember[]): OrderRow[] {
  const sorted = [...members].sort((a, b) => a.position - b.position)
  const row = (member: PoolMember): OrderRow => ({ kind: 'member', member })
  return [...sorted.filter((m) => !m.backup).map(row), LINE, ...sorted.filter((m) => m.backup).map(row)]
}

/** The members after the row at `from` went to `to`; what is below the line is a backup. */
export function reorder(rows: readonly OrderRow[], from: number, to: number): PoolMember[] {
  const next = moved(rows, from, Math.min(Math.max(to, 0), rows.length - 1))
  const line = next.findIndex((r) => r.kind === 'line')
  return next.flatMap((r, i) => (r.kind === 'member' ? [{ ...r.member, backup: i > line }] : [])).map((m, position) => ({ ...m, position }))
}

/** What the server keeps of a member. */
export const memberIn = ({ account_id, backup, paused, limit_five_hour, weight, max_concurrency }: PoolMemberIn): PoolMemberIn => ({
  account_id,
  backup,
  paused,
  limit_five_hour,
  weight: weight ?? 1,
  max_concurrency: max_concurrency ?? null,
})

/** Members after choosing who belongs: those that stay keep their place, new ones come after them. */
export function withAccounts(members: readonly PoolMember[], ids: ReadonlySet<string>): PoolMemberIn[] {
  const kept = [...members].sort((a, b) => a.position - b.position).filter((m) => ids.has(m.account_id))
  const known = new Set(kept.map((m) => m.account_id))
  const added = [...ids].filter((id) => !known.has(id))
  return [
    ...kept.map(memberIn),
    ...added.map((account_id) => ({ account_id, backup: false, paused: false, limit_five_hour: null, weight: 1, max_concurrency: null })),
  ]
}
