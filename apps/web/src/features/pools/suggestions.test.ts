import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'
import type { Provider } from '@/features/accounts/vendors'

import { poolSuggestions } from './suggestions'

const provider = (id: string, name: string, supports: string[] = ['switch']) =>
  ({ id, name, icon: id, use: 'work', supports }) as unknown as Provider

const makeAccount = (
  id: string,
  logins: { account_id: string; provider: string; use: 'work' | 'chat' | 'gateway'; pool_id: string | null }[],
  status: Account['status'] = 'ok',
) => ({ id, status, logins }) as unknown as Account

describe('smart pool suggestions', () => {
  const providers = [provider('toolA', 'Tool A'), provider('toolB', 'Tool B', [])]

  it('suggests launch and gateway pools for 2+ active unpooled logins', () => {
    const accounts = [
      makeAccount('1', [{ account_id: 'l1', provider: 'toolA', use: 'work', pool_id: null }]),
      makeAccount('2', [{ account_id: 'l2', provider: 'toolA', use: 'work', pool_id: null }]),
      makeAccount('3', [{ account_id: 'l3', provider: 'toolA', use: 'work', pool_id: 'existing-pool' }]),
      makeAccount('4', [{ account_id: 'l4', provider: 'toolB', use: 'work', pool_id: null }]),
      makeAccount('5', [{ account_id: 'l5', provider: 'toolB', use: 'work', pool_id: null }]),
      makeAccount('6', [{ account_id: 'k1', provider: 'apiA', use: 'gateway', pool_id: null }]),
      makeAccount('7', [{ account_id: 'k2', provider: 'apiB', use: 'gateway', pool_id: null }]),
      makeAccount('8', [{ account_id: 'k3', provider: 'apiC', use: 'gateway', pool_id: null }], 'paused'),
    ]

    const list = poolSuggestions(accounts, providers)
    expect(list).toHaveLength(2)
    expect(list[0]).toMatchObject({ key: 'launch:toolA', use: 'launch', provider: 'toolA', count: 2, accountIds: ['l1', 'l2'] })
    expect(list[1]).toMatchObject({ key: 'gateway:api', use: 'gateway', provider: null, count: 2, accountIds: ['k1', 'k2'] })
  })

  it('returns empty when fewer than 2 unpooled accounts exist per group', () => {
    const accounts = [makeAccount('1', [{ account_id: 'l1', provider: 'toolA', use: 'work', pool_id: null }])]
    expect(poolSuggestions(accounts, providers)).toEqual([])
  })
})
