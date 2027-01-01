import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'
import type { Provider } from '@/features/accounts/vendors'
import type { GatewayModel } from '@/features/gateway/api'
import type { Pool } from '@/features/pools/api'

import { bindingKey, firstUsable, isEmptyPool, sourceText } from './bindings'
import { modelsOf, serviceChoices } from './services'

const claude = { id: 'claude', kind: 'tool', cli_switch_protocols: ['messages'], cli_switch_in_window: true } as unknown as Provider
const grok = { ...claude, id: 'grok', cli_switch_in_window: false } as unknown as Provider
const providers = new Map([
  ['deepseek', { id: 'deepseek', gateway_protocols: ['chat', 'messages'] } as unknown as Provider],
  ['openai', { id: 'openai', gateway_protocols: ['chat', 'responses'] } as unknown as Provider],
])
const key = (id: string, provider: string) =>
  ({ id, kind: 'api', provider, name: id, status: 'ok', options: {}, logins: [{ account_id: id, provider }] }) as unknown as Account
const pools = [
  { id: 'p1', use: 'gateway', members: [{ account_id: 'k1' }] },
  { id: 'p2', use: 'launch', provider: 'claude', members: [] },
] as unknown as Pool[]
const accounts = [key('k1', 'deepseek'), key('k2', 'openai')]

const offered = (tool: Provider | undefined, rights: { keys: boolean; gateway: boolean }) => serviceChoices(tool, pools, accounts, providers, rights).map(bindingKey)

describe('what a window can work with instead of an account', () => {
  it('is a pool of the gateway, and a key that speaks the language of the tool', () => {
    expect(offered(claude, { keys: true, gateway: true })).toEqual(['pool:p1', 'account:k1'])
  })

  it('is no key for somebody who may not see one', () => {
    expect(offered(claude, { keys: false, gateway: true })).toEqual(['pool:p1'])
    expect(offered(claude, { keys: false, gateway: false })).toEqual([])
  })

  it('is nothing for a tool whose own settings would have to change', () => {
    expect(offered(grok, { keys: true, gateway: true })).toEqual([])
    expect(offered(undefined, { keys: true, gateway: true })).toEqual([])
  })

  it('begins with one that works, not with a pool nobody is in', () => {
    const empty = { kind: 'pool', pool: { members: [] } } as never
    expect([isEmptyPool(empty), isEmptyPool({ kind: 'pool', pool: pools[0]! }), isEmptyPool({ kind: 'account' }), isEmptyPool(undefined)]).toEqual([true, false, false, false])
    expect(firstUsable([{ value: 'a', empty: true }, { value: 'b' }, { value: 'c' }])).toBe('b')
    expect(firstUsable([{ value: 'a', empty: true }]), 'it is all there is').toBe('a')
    expect(firstUsable([])).toBe('')
  })

  it('offers the models behind it', () => {
    const model = (name: string, account: string, more: Partial<GatewayModel> = {}) =>
      ({ name, enabled: true, order: [{ account_id: account, model: `maker/${name}` }], ...more }) as unknown as GatewayModel
    const models = [model('deepseek-chat', 'k1'), model('gpt-6', 'k2'), model('daily', 'k1', { alias_of: 'deepseek-chat' }), model('claude-*', 'k1', { alias_of: 'deepseek-chat' }), model('painter', 'k1', { makes: 'image' })]
    const [pool, account] = serviceChoices(claude, pools, accounts, providers, { keys: true, gateway: true })
    expect(modelsOf(pool, models).map((m) => m.name)).toEqual(['deepseek-chat', 'daily'])
    expect(modelsOf(account, models).map((m) => m.name), 'without the gateway only what the service itself calls them').toEqual(['maker/deepseek-chat'])
    expect(modelsOf(pool, [model('old', 'k1', { enabled: false })])).toEqual([])
    expect(modelsOf(undefined, models)).toEqual([])
  })
})

describe('what a window works with, in words', () => {
  const names = new Map([['k1', { name: 'DeepSeek' }]])
  const window = { active_account_id: null, account_id: 'k1', pool_id: null, via: 'key' as const, model: 'deepseek-chat' }

  it('names the service and the model', () => {
    expect(sourceText(window, names)).toBe('DeepSeek · deepseek-chat')
    expect(sourceText({ ...window, via: 'login', model: null }, names)).toBe('DeepSeek')
  })

  it('names the pool where the gateway chooses', () => {
    const through = { ...window, account_id: null, pool_id: 'p1', via: 'gateway' as const }
    expect(sourceText(through, names, new Map([['p1', { name: '团队' }]]))).toBe('团队 · deepseek-chat')
    expect(sourceText({ ...through, model: null }, names)).toBe('')
  })
})
