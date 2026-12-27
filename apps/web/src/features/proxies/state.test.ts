import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'

import type { Proxy } from './api'
import { countriesOf, crowded, exitOf, historyStats, qualityLevel, substitutes } from './state'

const proxy = (id: string, country: string | null, fields: Partial<Proxy> = {}) =>
  ({ id, state: 'ok', latency_ms: 100, exit: country ? { country, ip: '192.0.2.1' } : null, pending_exit: null, ...fields }) as unknown as Proxy
const account = (proxy_id: string | null, status = 'ok') => ({ proxy_id, status }) as unknown as Account

describe('proxies', () => {
  it('are judged by their score', () => {
    expect([94, 80, 60, 59, 40, 12].map(qualityLevel)).toEqual(['clean', 'clean', 'fine', 'fair', 'fair', 'risky'])
  })

  it('average only the checks that worked', () => {
    expect(historyStats([100, 0, 200, 0])).toEqual({ average: 150, success: 50 })
    expect(historyStats([0, 0])).toEqual({ average: null, success: 0 })
    expect(historyStats([])).toBeNull()
  })

  it('are crowded when more than two accounts in use share one', () => {
    const list = [proxy('a', 'US'), proxy('b', 'JP')]
    const two = [account('a'), account('a'), account('a', 'paused'), account(null)]
    expect(crowded(list, two)).toBeNull()
    expect(crowded(list, [...two, account('a'), account('b')])).toMatchObject({ proxy: { id: 'a' }, count: 3 })
  })

  it('are grouped by where they lead now', () => {
    const moved = proxy('c', 'US', { pending_exit: { country: 'NL', ip: '192.0.2.9' } as Proxy['exit'] })
    expect(exitOf(moved)?.country).toBe('NL')
    expect(countriesOf([proxy('a', 'US'), proxy('b', 'US'), moved, proxy('d', null)])).toEqual([
      { country: 'US', count: 2 },
      { country: 'NL', count: 1 },
    ])
  })

  it('are replaced by one of the same country, else by the fastest that works', () => {
    const from = proxy('a', 'US')
    const list = [from, proxy('b', 'JP', { latency_ms: 50 }), proxy('c', 'US', { latency_ms: 180 }), proxy('d', 'SG', { state: 'down' }), proxy('e', 'DE', { latency_ms: 40 })]
    expect(substitutes(list, from).map((p) => p.id)).toEqual(['c', 'e', 'b'])
  })
})
