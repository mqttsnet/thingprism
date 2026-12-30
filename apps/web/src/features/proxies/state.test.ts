import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'

import type { Proxy } from './api'
import {
  countPasteLines,
  countriesOf,
  crowded,
  exitOf,
  filterAndSortProxies,
  historyStats,
  isProblem,
  matchesProxy,
  qualityLevel,
  substitutes,
} from './state'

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

  it('filter by status, search text and sort by latency, quality or users', () => {
    const a = proxy('a', 'US', { name: 'Alpha', host: '10.0.0.1', latency_ms: 200, accounts: 3, quality: { score: 70 } as Proxy['quality'] })
    const b = proxy('b', 'JP', { name: 'Beta', host: '10.0.0.2', latency_ms: 45, accounts: 0, quality: { score: 92 } as Proxy['quality'] })
    const c = proxy('c', 'US', { name: 'Gamma', state: 'down', latency_ms: null, accounts: 1, quality: null })
    const list = [a, b, c]

    expect(isProblem(c)).toBe(true)
    expect(isProblem(a)).toBe(false)
    expect(matchesProxy(b, '10.0.0.2')).toBe(true)
    expect(matchesProxy(b, 'alpha')).toBe(false)

    expect(filterAndSortProxies(list, { country: '', status: 'problem', q: '', sort: 'default' }).map((p) => p.id)).toEqual(['c'])
    expect(filterAndSortProxies(list, { country: '', status: 'idle', q: '', sort: 'default' }).map((p) => p.id)).toEqual(['b'])
    expect(filterAndSortProxies(list, { country: '', status: 'all', q: '', sort: 'latency' }).map((p) => p.id)).toEqual(['b', 'a', 'c'])
    expect(filterAndSortProxies(list, { country: '', status: 'all', q: '', sort: 'quality' }).map((p) => p.id)).toEqual(['b', 'a', 'c'])
    expect(filterAndSortProxies(list, { country: '', status: 'all', q: '', sort: 'users' }).map((p) => p.id)).toEqual(['a', 'c', 'b'])
  })

  it('counts non-empty non-comment pasted lines', () => {
    expect(countPasteLines('# comment\n\n1.2.3.4:8080\n  socks5://a:b@c:1080  \n')).toBe(2)
  })
})
