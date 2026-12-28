import type { Account } from '@/features/accounts/api'
import { leadWindow } from '@/features/accounts/quota'
import { accountState, type AccountState, type StateContext } from '@/features/accounts/state'
import type { Pool } from '@/features/pools/api'

import type { Source } from './activity'

/** The right side of the overview: where the light goes, and what is left there. */
export type Row = AccountRow | PoolRow
interface Shared {
  key: string
  /** Names of what uses it now. */
  users: string[]
}
export interface AccountRow extends Shared {
  kind: 'account'
  account: Account
  state: AccountState
  remaining: number | null
  /** Nothing goes through at the moment, and somebody has to do something about it. */
  stuck: boolean
}
export interface PoolRow extends Shared {
  kind: 'pool'
  pool: Pool
  /** The account it uses now, or would take next. */
  current: Account | undefined
}

/** As many as there are without a measured room. */
export const MOST_ROWS = 7
/** Accounts outside every pool, below the pools. */
const LOOSE_ACCOUNTS = 3

const STUCK: readonly AccountState['code'][] = ['needs_login', 'proxy_down', 'proxy_gone', 'exit_changed']
type Accounts = ReadonlyMap<string, Account>

function accountRow(account: Account, users: string[], context: StateContext): AccountRow {
  const state = accountState(account, context)
  return {
    kind: 'account',
    key: `account:${account.id}`,
    account,
    state,
    users,
    remaining: leadWindow(account)?.remaining ?? null,
    stuck: STUCK.includes(state.code),
  }
}

const has = (account: Account, loginIds: ReadonlySet<string>) => account.logins.some((l) => loginIds.has(l.account_id))
const members = (pools: readonly Pool[]) => new Set(pools.flatMap((p) => p.members.map((m) => m.account_id)))
const usersOf = (sources: readonly Source[], uses: (source: Source) => boolean) => sources.filter(uses).map((s) => s.name)
const usedBy = (sources: readonly Source[], account: Account) =>
  usersOf(sources, (s) => account.logins.some((l) => l.account_id === s.account_id))

/**
 * Accounts in use are always there, then those in a pool, then any. They stand in the order of the list,
 * so nothing jumps when a window opens.
 */
export function accountRows(accounts: readonly Account[], pools: readonly Pool[], sources: readonly Source[], context: StateContext, most = MOST_ROWS): AccountRow[] {
  const inPool = members(pools)
  const on = accounts.filter((a) => a.status !== 'paused')
  const rank = (a: Account) => (usedBy(sources, a).length ? 0 : has(a, inPool) ? 1 : 2)
  const chosen = new Set([...on].sort((a, b) => rank(a) - rank(b)).slice(0, most))
  return on.filter((a) => chosen.has(a)).map((a) => accountRow(a, usedBy(sources, a), context))
}

export function poolRows(
  accounts: readonly Account[],
  byId: Accounts,
  pools: readonly Pool[],
  sources: readonly Source[],
  context: StateContext,
  most = MOST_ROWS,
): Row[] {
  const shown = pools.filter((p) => p.members.length > 0).slice(0, most)
  const inPool = members(pools)
  const loose = accounts
    .filter((a) => a.status !== 'paused' && !has(a, inPool))
    .map((a) => accountRow(a, usedBy(sources, a), context))
    .sort((a, b) => Number(b.users.length > 0) - Number(a.users.length > 0))
  return [
    ...shown.map((pool): PoolRow => {
      const using = sources.filter((s) => s.pool_id === pool.id)
      const id = using[0]?.account_id ?? pool.next_account_id
      return { kind: 'pool', key: `pool:${pool.id}`, pool, users: using.map((s) => s.name), current: id ? byId.get(id) : undefined }
    }),
    ...loose.slice(0, Math.min(LOOSE_ACCOUNTS, most - shown.length)),
  ]
}

/** The row a source leads to; its pool when pools are shown, else its account. */
export function rowOf(rows: readonly Row[], source: Pick<Source, 'account_id' | 'pool_id'>): Row | undefined {
  return (
    rows.find((r) => r.kind === 'pool' && r.pool.id === source.pool_id) ??
    rows.find((r) => r.kind === 'account' && r.account.logins.some((l) => l.account_id === source.account_id))
  )
}
