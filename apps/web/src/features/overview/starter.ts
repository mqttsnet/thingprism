import type { Account } from '@/features/accounts/api'
import type { AccountState } from '@/features/accounts/state'
import type { VendorInfo } from '@/features/accounts/vendors'

export type OverviewMode = 'empty' | 'flow'

/**
 * Decide which Overview layout serves the user best:
 * - 0 accounts: zero-friction launchpad with animated Prism spectrum hero.
 * - 1+ accounts: always show the signature live Prism Flow dashboard (matching the ThingPrism prototype).
 */
export function overviewMode(input: {
  totalAccounts: number
  activeAccounts?: number
  activeSources?: number
  todayRequests?: number
  preferFlow?: boolean
}): OverviewMode {
  return input.totalAccounts === 0 ? 'empty' : 'flow'
}

export type PrimaryActionKind = 'relogin' | 'proxy' | 'work' | 'chat' | 'gateway'

/** Pick the single most helpful primary action for an account on the Overview workbench. */
export function primaryActionFor(
  account: Pick<Account, 'kind' | 'logins'>,
  state: Pick<AccountState, 'code'>,
  vendor: Pick<VendorInfo, 'work' | 'chat' | 'gateway'> | undefined,
  canChat: boolean,
  hasGateway: boolean,
): PrimaryActionKind {
  if (state.code === 'needs_login') return 'relogin'
  if (state.code === 'proxy_down' || state.code === 'exit_changed' || state.code === 'proxy_gone') return 'proxy'
  if (account.kind === 'api') return hasGateway ? 'gateway' : 'work'
  if (vendor?.work || account.logins.some((l) => l.use === 'work')) return 'work'
  if (canChat && (vendor?.chat || account.logins.some((l) => l.use === 'chat'))) return 'chat'
  return hasGateway ? 'gateway' : 'work'
}

export interface StarterStep {
  id: 'secondAccount' | 'proxy' | 'pool' | 'gateway'
  done: boolean
}

export function starterSteps(input: {
  accountCount: number
  proxyCount: number
  poolCount: number
  gatewayAppCount: number
  hasGateway: boolean
}): StarterStep[] {
  const steps: StarterStep[] = [
    { id: 'secondAccount', done: input.accountCount >= 2 },
    { id: 'proxy', done: input.proxyCount > 0 },
    { id: 'pool', done: input.poolCount > 0 },
  ]
  if (input.hasGateway) {
    steps.push({ id: 'gateway', done: input.gatewayAppCount > 0 })
  }
  return steps
}
