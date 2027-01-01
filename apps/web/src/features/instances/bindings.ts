import type { Account, Login } from '@/features/accounts/api'
import type { Provider } from '@/features/accounts/vendors'
import type { Pool } from '@/features/pools/api'

import type { Instance } from './api'
import type { Binding } from './windowForm'

/** What a window of one tool can run with: its pools, then the accounts signed in to it. */
export type BindingChoice =
  | { kind: 'pool'; id: string; pool: Pool }
  | { kind: 'account'; id: string; account: Account; login: Login }

export function bindingChoices(provider: string, pools: readonly Pool[], accounts: readonly Account[]): BindingChoice[] {
  return [
    ...pools.filter((p) => p.use === 'launch' && p.provider === provider).map((pool) => ({ kind: 'pool' as const, id: pool.id, pool })),
    ...accounts
      .filter((a) => a.status !== 'paused')
      .flatMap((account) =>
        account.logins
          .filter((login) => login.provider === provider && login.status !== 'needs_login')
          .map((login) => ({ kind: 'account' as const, id: login.account_id, account, login })),
      ),
  ]
}

/** A pool nobody is in. It can be chosen, but nothing would work with it. */
export const isEmptyPool = (choice: { kind: 'account' } | { kind: 'pool'; pool: Pick<Pool, 'members'> } | undefined) => choice?.kind === 'pool' && !choice.pool.members.length

/** What is chosen when nobody has chosen yet: the first that works. */
export const firstUsable = (options: readonly { value: string; empty?: boolean }[]): string => (options.find((o) => !o.empty) ?? options[0])?.value ?? ''

/** Tools a window can be made for: those with something to run with, and the one that is chosen already. */
export function usableTools(
  providers: readonly Provider[],
  pools: readonly Pool[],
  accounts: readonly Account[],
  chosen = '',
  others: (tool: Provider) => boolean = () => false,
): Provider[] {
  return providers.filter((p) => p.use === 'work' && (p.id === chosen || bindingChoices(p.id, pools, accounts).length > 0 || others(p)))
}

/** 「DeepSeek · deepseek-chat」: what a window works with, for where there is only room for words. */
export function sourceText(
  window: Pick<Instance, 'active_account_id' | 'account_id' | 'pool_id' | 'via' | 'model'>,
  accounts: ReadonlyMap<string, Pick<Account, 'name'>>,
  pools?: ReadonlyMap<string, Pick<Pool, 'name'>>,
): string {
  const id = window.active_account_id ?? window.account_id
  const name = window.via === 'gateway' ? window.pool_id && pools?.get(window.pool_id)?.name : id && accounts.get(id)?.name
  return [name, window.model].filter(Boolean).join(' · ')
}

/** One string for a select; the kind is part of it because both have ids of the same form. */
export const bindingKey = (binding: Binding | null | undefined) => (binding ? `${binding.kind}:${binding.id}` : '')

export function bindingFrom(key: string): Binding | null {
  const [kind, id] = key.split(':')
  return id && (kind === 'account' || kind === 'pool') ? { kind, id } : null
}

/** The two fields the server takes it in. */
export const bindingBody = (binding: Binding | null) => ({
  account_id: binding?.kind === 'account' ? binding.id : null,
  pool_id: binding?.kind === 'pool' ? binding.id : null,
})
