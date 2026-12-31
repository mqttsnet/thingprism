import { describe, expect, it } from 'vitest'

import type { Account } from './api'
import { diagnoseAccounts } from './health'
import type { StateContext } from './state'

const now = new Date('2026-12-30T10:00:00Z')
const context: StateContext = {
  proxies: new Map([['p-down', { id: 'p-down', state: 'down' } as never]]),
  lowPercent: 20,
  now,
}

const make = (id: string, fields: Partial<Account> = {}): Account =>
  ({
    id,
    name: `Acc ${id}`,
    vendor_id: 'openai',
    provider: 'codex',
    kind: 'tool',
    status: 'ok',
    expires_on: null,
    proxy_id: null,
    cooldown_until: null,
    resting_models: [],
    quota: { windows: [{ scope: 'all', kind: 'five_hour', remaining: 85, resets_at: null }] },
    logins: [],
    tags: [],
    ...fields,
  }) as unknown as Account

describe('account health diagnosis', () => {
  it('detects sign-in, proxy, expiring, cooling and low-quota issues while skipping paused accounts', () => {
    const accounts = [
      make('healthy'),
      make('paused', { status: 'paused', expires_on: '2026-12-01' }),
      make('signed-out', { status: 'needs_login' }),
      make('bad-proxy', { proxy_id: 'p-down' }),
      make('expiring', { expires_on: '2027-01-02' }),
      make('cooling', { cooldown_until: '2026-12-30T11:00:00Z' }),
      make('low', { quota: { windows: [{ scope: 'all', kind: 'five_hour', remaining: 10, resets_at: null }] } as never }),
    ]

    const report = diagnoseAccounts(accounts, context)
    expect(report.totalAccounts).toBe(6)
    expect(report.healthyAccounts).toBe(1)
    expect(report.coolingAccounts.map((a) => a.id)).toEqual(['cooling'])
    expect(report.findings.map((f) => `${f.account.id}:${f.kind}`)).toEqual([
      'signed-out:sign_in',
      'bad-proxy:proxy',
      'expiring:expired',
      'cooling:cooling',
      'low:low',
    ])
  })

  it('reports zero findings when all active accounts are healthy', () => {
    const report = diagnoseAccounts([make('a'), make('b')], context)
    expect(report.findings).toEqual([])
    expect(report.healthyAccounts).toBe(2)
  })
})
