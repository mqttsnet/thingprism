import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'
import type { Provider } from '@/features/accounts/vendors'
import type { Pool } from '@/features/pools/api'

import { bindingBody, bindingChoices, bindingFrom, bindingKey, usableTools } from './bindings'

const account = (id: string, provider: string, status = 'ok', own = 'ok') =>
  ({ id, status: own, logins: [{ account_id: id, provider, status }] }) as unknown as Account
const pool = (id: string, provider: string | null, use = 'launch') => ({ id, provider, use }) as unknown as Pool

describe('what a window can run with', () => {
  it('is a pool or an account of its tool that can be used now', () => {
    const pools = [pool('p1', 'codex'), pool('p2', 'claude'), pool('p3', null, 'gateway')]
    const accounts = [account('a1', 'codex'), account('a2', 'codex', 'needs_login'), account('a3', 'claude'), account('a4', 'codex', 'ok', 'paused')]
    expect(bindingChoices('codex', pools, accounts).map(bindingKey)).toEqual(['pool:p1', 'account:a1'])
  })

  it('decides which tools a window can be made for', () => {
    const tool = (id: string, use = 'work') => ({ id, use }) as unknown as Provider
    const providers = [tool('grok'), tool('codex'), tool('site', 'chat')]
    const accounts = [account('a1', 'codex'), account('a2', 'site')]
    expect(usableTools(providers, [], accounts).map((p) => p.id)).toEqual(['codex'])
    expect(usableTools(providers, [], accounts, 'grok').map((p) => p.id)).toEqual(['grok', 'codex'])
  })

  it('travels through a select and to the server', () => {
    expect(bindingFrom('pool:p1')).toEqual({ kind: 'pool', id: 'p1' })
    expect(bindingFrom('')).toBeNull()
    expect(bindingFrom('window:x')).toBeNull()
    expect(bindingBody({ kind: 'account', id: 'a1' })).toEqual({ account_id: 'a1', pool_id: null })
    expect(bindingBody(null)).toEqual({ account_id: null, pool_id: null })
  })
})
