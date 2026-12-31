import type { Account } from '@/features/accounts/api'
import type { Provider } from '@/features/accounts/vendors'

import type { Pool } from './api'

export interface PoolSuggestion {
  key: string
  use: Pool['use']
  provider: string | null
  providerName: string | null
  icon: string
  accountIds: string[]
  count: number
}

/**
 * Finds groups of 2+ active unpooled logins that can be turned into a pool in one click:
 * either accounts of the same switchable work tool, or API keys for a gateway pool.
 */
export function poolSuggestions(accounts: readonly Account[], providers: readonly Provider[]): PoolSuggestion[] {
  const byTool = new Map<string, { provider: Provider; ids: string[] }>()
  const gatewayIds: string[] = []
  const switchable = new Map(
    providers.filter((p) => p.use === 'work' && p.supports.includes('switch')).map((p) => [p.id, p]),
  )

  for (const account of accounts) {
    if (account.status === 'paused') continue
    for (const login of account.logins) {
      if (login.pool_id) continue
      if (login.use === 'gateway') {
        gatewayIds.push(login.account_id)
      } else {
        const provider = switchable.get(login.provider)
        if (!provider) continue
        const bucket = byTool.get(provider.id) ?? { provider, ids: [] }
        bucket.ids.push(login.account_id)
        byTool.set(provider.id, bucket)
      }
    }
  }

  const out: PoolSuggestion[] = []
  for (const { provider, ids } of byTool.values()) {
    if (ids.length < 2) continue
    out.push({
      key: `launch:${provider.id}`,
      use: 'launch',
      provider: provider.id,
      providerName: provider.name,
      icon: provider.icon,
      accountIds: ids,
      count: ids.length,
    })
  }
  if (gatewayIds.length >= 2) {
    out.push({
      key: 'gateway:api',
      use: 'gateway',
      provider: null,
      providerName: null,
      icon: 'key',
      accountIds: gatewayIds,
      count: gatewayIds.length,
    })
  }
  return out.sort((a, b) => b.count - a.count)
}
