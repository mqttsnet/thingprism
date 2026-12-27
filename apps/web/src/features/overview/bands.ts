import type { Account } from '@/features/accounts/api'
import { leadWindow } from '@/features/accounts/quota'
import { accountState, type AccountState, type StateContext } from '@/features/accounts/state'
import type { Pool } from '@/features/pools/api'

/** What the light turns into: one bar per pool or account. */
export type Band =
  | { kind: 'pool'; key: string; pool: Pool; remaining: number | null; dim: boolean }
  | { kind: 'account'; key: string; account: Account; remaining: number | null; state: AccountState; dim: boolean }

/** As many as fit without scrolling. */
const MAX_BANDS = 7
/** Accounts outside every pool, shown below the pools. */
const LOOSE_ACCOUNTS = 3

function accountBand(account: Account, context: StateContext): Band {
  const state = accountState(account, context)
  return {
    kind: 'account',
    key: `account:${account.id}`,
    account,
    state,
    remaining: leadWindow(account)?.remaining ?? null,
    dim: state.code === 'needs_login',
  }
}

const inUse = (account: Account) => account.status !== 'paused'

export function poolBands(pools: readonly Pool[], accounts: readonly Account[], context: StateContext): Band[] {
  const shown = pools.filter((p) => p.members.length > 0).slice(0, MAX_BANDS)
  const pooled = new Set(pools.flatMap((p) => p.members.map((m) => m.account_id)))
  const loose = accounts.filter((a) => inUse(a) && !a.logins.some((l) => pooled.has(l.account_id)))
  return [
    ...shown.map((pool): Band => ({ kind: 'pool', key: `pool:${pool.id}`, pool, remaining: pool.remaining, dim: pool.remaining === null })),
    ...loose.slice(0, Math.min(LOOSE_ACCOUNTS, MAX_BANDS - shown.length)).map((a) => accountBand(a, context)),
  ]
}

export function accountBands(accounts: readonly Account[], context: StateContext): Band[] {
  return accounts
    .filter(inUse)
    .slice(0, MAX_BANDS)
    .map((a) => accountBand(a, context))
}
