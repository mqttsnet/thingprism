import { describe, expect, it } from 'vitest'

import { overviewMode, primaryActionFor, starterSteps } from './starter'

describe('progressive overview modes and starter guidance', () => {
  it('picks empty for 0 accounts, spotlight for 1 idle account, and flow when busy or multi-account', () => {
    expect(overviewMode({ totalAccounts: 0, activeAccounts: 0, activeSources: 0, todayRequests: 0, preferFlow: false })).toBe('empty')
    expect(overviewMode({ totalAccounts: 1, activeAccounts: 1, activeSources: 0, todayRequests: 0, preferFlow: false })).toBe('spotlight')
    expect(overviewMode({ totalAccounts: 1, activeAccounts: 1, activeSources: 1, todayRequests: 0, preferFlow: false })).toBe('flow')
    expect(overviewMode({ totalAccounts: 1, activeAccounts: 1, activeSources: 0, todayRequests: 3, preferFlow: false })).toBe('flow')
    expect(overviewMode({ totalAccounts: 1, activeAccounts: 1, activeSources: 0, todayRequests: 0, preferFlow: true })).toBe('flow')
    expect(overviewMode({ totalAccounts: 2, activeAccounts: 2, activeSources: 0, todayRequests: 0, preferFlow: false })).toBe('flow')
  })

  it('picks context-aware primary action by account health and capability', () => {
    expect(primaryActionFor({ kind: 'tool', logins: [] }, { code: 'needs_login' }, undefined, true, true)).toBe('relogin')
    expect(primaryActionFor({ kind: 'tool', logins: [] }, { code: 'proxy_down' }, undefined, true, true)).toBe('proxy')
    expect(primaryActionFor({ kind: 'api', logins: [] }, { code: 'ok' }, undefined, true, true)).toBe('gateway')
    expect(primaryActionFor({ kind: 'tool', logins: [{ use: 'work' } as never] }, { code: 'ok' }, undefined, true, true)).toBe('work')
    expect(primaryActionFor({ kind: 'tool', logins: [{ use: 'chat' } as never] }, { code: 'ok' }, undefined, true, true)).toBe('chat')
  })

  it('computes live workspace checklist steps and respects gateway feature flag', () => {
    const withGw = starterSteps({ accountCount: 1, proxyCount: 2, poolCount: 0, gatewayAppCount: 1, hasGateway: true })
    expect(withGw).toEqual([
      { id: 'secondAccount', done: false },
      { id: 'proxy', done: true },
      { id: 'pool', done: false },
      { id: 'gateway', done: true },
    ])
    const noGw = starterSteps({ accountCount: 2, proxyCount: 0, poolCount: 1, gatewayAppCount: 0, hasGateway: false })
    expect(noGw.map((s) => s.id)).toEqual(['secondAccount', 'proxy', 'pool'])
  })
})
