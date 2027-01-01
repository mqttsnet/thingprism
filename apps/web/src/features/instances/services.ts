import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts, type Account } from '@/features/accounts/api'
import { useVendors, type Provider } from '@/features/accounts/vendors'
import { compatibleAccounts } from '@/features/devices/cliTools'
import { useGatewayModels, type GatewayModel } from '@/features/gateway/api'
import { answeredBy, listedBy, type ModelChoice } from '@/features/gateway/models'
import { usePools, type Pool } from '@/features/pools/api'

/** What a window can work with when nobody is signed in to the vendor in it: an API key, or a pool of the gateway. */
export type ServiceChoice = { kind: 'account'; id: string; account: Account } | { kind: 'pool'; id: string; pool: Pool }

export interface Rights {
  /** A key that is handed to a computer can be read there, so only who may change the keys chooses one. */
  keys: boolean
  gateway: boolean
}

export function serviceChoices(
  tool: Provider | undefined,
  pools: readonly Pool[],
  accounts: readonly Account[],
  providers: ReadonlyMap<string, Provider>,
  rights: Rights,
): ServiceChoice[] {
  if (!tool?.cli_switch_in_window) return []
  const keys = rights.keys ? compatibleAccounts(tool, accounts, providers) : []
  return [
    ...(rights.gateway ? pools.filter((p) => p.use === 'gateway').map((pool) => ({ kind: 'pool' as const, id: pool.id, pool })) : []),
    ...keys.map((account) => ({ kind: 'account' as const, id: account.logins[0]?.account_id ?? account.id, account })),
  ]
}

/** The models there are behind a choice, as its services list them. */
export function modelsOf(choice: ServiceChoice | undefined, models: readonly GatewayModel[]): ModelChoice[] {
  if (!choice) return []
  return choice.kind === 'account' ? listedBy(models, choice.id) : answeredBy(models, choice.pool.members.map((m) => m.account_id))
}

/** For the person who is looking. */
export function useServices() {
  const { allowed, workspace } = useWorkspace()
  const accounts = useAccounts()
  const pools = usePools()
  const models = useGatewayModels()
  const { providerById } = useVendors()
  const rights = computed<Rights>(() => ({
    keys: allowed('accounts.manage'),
    gateway: !!workspace.value?.features.includes('gateway') && allowed('gateway.connect'),
  }))
  return {
    choicesFor: (tool: Provider | undefined) => serviceChoices(tool, pools.data.value ?? [], accounts.data.value ?? [], providerById.value, rights.value),
    modelsFor: (choice: ServiceChoice | undefined) => modelsOf(choice, models.data.value ?? []),
  }
}
