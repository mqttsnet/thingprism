import { describe, expect, it } from 'vitest'

import type { Account } from './api'
import { activeClientEntry, clientEntriesFor } from './clientAuth'

const makeQuota = (remaining: number): Account['quota'] => ({
  error: null,
  observed_at: null,
  source: 'test',
  stale: false,
  windows: [{ kind: 'day', remaining, scope: 'all' }],
})

const makeAccount = (overrides: Partial<Account> = {}): Account =>
  ({
    id: 'acc-1',
    name: 'Work A',
    provider: 'workbuddy',
    vendor_id: 'workbuddy',
    kind: 'tool',
    login_method: 'app',
    status: 'ok',
    is_default: false,
    email: null,
    plan: 'Pro',
    quota: null,
    tags: [],
    logins: [
      {
        account_id: overrides.id ?? 'acc-1',
        provider: overrides.provider ?? 'workbuddy',
        use: 'work',
        status: overrides.status ?? 'ok',
        quota: overrides.quota ?? null,
      },
    ],
    ...overrides,
  }) as unknown as Account

describe('clientAuth', () => {
  it('orders default first, then ready accounts by remaining quota, then needs_login and paused', () => {
    const accounts = [
      makeAccount({ id: 'a-paused', name: 'Paused', status: 'paused' }),
      makeAccount({ id: 'a-low', name: 'Low', quota: makeQuota(20) }),
      makeAccount({ id: 'a-high', name: 'High', quota: makeQuota(85) }),
      makeAccount({ id: 'a-expired', name: 'Expired', status: 'needs_login' }),
      makeAccount({ id: 'a-def', name: 'Default', is_default: true, quota: makeQuota(40) }),
    ]

    const entries = clientEntriesFor('workbuddy', accounts)
    expect(entries.map((e) => e.account.id)).toEqual(['a-def', 'a-high', 'a-low', 'a-expired', 'a-paused'])
    expect(activeClientEntry(entries)?.account.id).toBe('a-def')
  })
})
