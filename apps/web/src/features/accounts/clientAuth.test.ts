import { describe, expect, it } from 'vitest'

import type { Account } from './api'
import { activeClientEntry, canQuickMakeDefault, clientAuthSummaries, clientEntriesFor } from './clientAuth'
import type { Provider } from './vendors'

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

const makeProvider = (id: string, name: string): Provider =>
  ({
    id,
    name,
    vendor_id: id,
    kind: 'tool',
    use: 'work',
    icon: id,
    login_methods: ['app', 'existing'],
  }) as unknown as Provider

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

  it('summarizes only AI clients with authorized accounts and tracks needs_login count', () => {
    const providers = [makeProvider('workbuddy', 'WorkBuddy'), makeProvider('deepseek_dsh', 'DeepSeek Harness'), makeProvider('trae', 'TRAE')]
    const accounts = [
      makeAccount({ id: 'wb-1', provider: 'workbuddy', vendor_id: 'workbuddy', is_default: true }),
      makeAccount({ id: 'wb-2', provider: 'workbuddy', vendor_id: 'workbuddy', status: 'needs_login' }),
      makeAccount({ id: 'dsh-1', provider: 'deepseek_dsh', vendor_id: 'deepseek', is_default: true }),
    ]

    const summaries = clientAuthSummaries(providers, accounts, [])
    expect(summaries.map((s) => s.provider.id)).toEqual(['workbuddy', 'deepseek_dsh'])
    expect(summaries[0]!.readyCount).toBe(1)
    expect(summaries[0]!.needsLoginCount).toBe(1)
    expect(summaries[1]!.active?.account.id).toBe('dsh-1')
  })

  it('enables quick make-default only when a tool has at least two accounts and target is not already default', () => {
    const solo = makeAccount({ id: 'solo', is_default: false })
    expect(canQuickMakeDefault(solo, [solo])).toBe(false)

    const a1 = makeAccount({ id: 'a1', is_default: true })
    const a2 = makeAccount({ id: 'a2', is_default: false })
    const a3 = makeAccount({ id: 'a3', is_default: false, status: 'paused' })
    expect(canQuickMakeDefault(a1, [a1, a2, a3])).toBe(false)
    expect(canQuickMakeDefault(a2, [a1, a2, a3])).toBe(true)
    expect(canQuickMakeDefault(a3, [a1, a2, a3])).toBe(false)
  })
})
