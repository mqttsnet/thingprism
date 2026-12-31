import { describe, expect, it } from 'vitest'

import { ACCOUNT_COLORS } from '@/app/accountColors'
import type { Account, Login, QuotaWindow } from '@/features/accounts/api'
import type { Instance } from '@/features/instances/api'
import type { Source } from '@/features/overview/activity'
import type { Pool } from '@/features/pools/api'
import type { Proxy } from '@/features/proxies/api'
import type { Usage } from '@/features/usage/api'
import { applyLanguage } from '@/shared/i18n/text'

import { MOST_BYTES, type BoardContent } from './content'
import { boardContent, type Facts } from './facts'
import { glanceOf } from './glance'

const NOW = new Date('2027-01-01T10:00:00Z')
const later = (minutes: number) => new Date(NOW.getTime() + minutes * 60_000).toISOString()

const quota = (...windows: Partial<QuotaWindow>[]) => ({ source: '', observed_at: null, stale: false, error: null, windows: windows.map((w) => ({ kind: 'five_hour', scope: '', ...w }) as QuotaWindow) })
const account = (id: string, change: Partial<Account> = {}): Account =>
  ({
    id,
    name: id,
    kind: 'tool',
    provider: 'some-tool',
    vendor_id: 'vendor',
    status: 'active',
    status_reason: null,
    color: '2',
    proxy_id: null,
    cooldown_until: null,
    quota: quota({ remaining: 81, resets_at: later(134) }, { kind: 'week', remaining: 64, resets_at: later(4300) }),
    logins: [{ account_id: `${id}-login`, quota: null } as Login],
    ...change,
  }) as Account
const window = (id: string, login: string | null, change: Partial<Instance> = {}): Instance =>
  ({ id, name: id, mine: true, theirs: false, state: 'running', provider: 'some-tool', account_id: login, active_account_id: null, last_used_at: null, started_at: null, ...change }) as Instance

function content(change: Partial<Facts> = {}) {
  const accounts = change.accounts ?? []
  return boardContent({
    accounts,
    byId: new Map(accounts.flatMap((a) => [[a.id, a] as const, ...a.logins.map((l) => [l.account_id, a] as const)])),
    windows: [],
    webViews: [],
    sources: [],
    pools: [],
    proxies: [],
    usage: undefined,
    extra: 0,
    minute: null,
    gateway: null,
    context: { proxies: new Map(), lowPercent: 20, now: NOW },
    icons: { vendor: () => 'openai', tool: () => 'claude', vendorName: () => 'Vendor' },
    chosen: new Set(),
    ...change,
  })
}

describe('an account on the board', () => {
  const only = (change: Partial<Account>, facts: Partial<Facts> = {}) => content({ accounts: [account('a', change)], ...facts }).accounts[0]!

  it('has its quotas, the one that runs out first in front, and its colour on light and dark', () => {
    expect(only({})).toMatchObject({
      quotas: [
        { label: '5 小时', title: '5 小时额度', left: 81, resets_at: later(134) },
        { label: '本周', title: '本周额度', left: 64 },
      ],
      state: 'ok',
      color: ACCOUNT_COLORS.light[1],
      color_dark: ACCOUNT_COLORS.dark[1],
      use: null,
    })
  })

  it('has no number where none is known', () => {
    expect(only({ quota: null })).toMatchObject({ quotas: [], amount: null, used_today: null, state: 'ok' })
    expect(only({ quota: quota({ remaining: null }) })).toMatchObject({ quotas: [] })
  })

  it('has the balance of an API account', () => {
    expect(only({ kind: 'api', quota: quota({ kind: 'credits', amount: '¥67.20' }) })).toMatchObject({ quotas: [], amount: '¥67.20', used_today: null })
  })

  it('has what an account without a quota used today, once that is known', () => {
    const usage = { by_account: [{ id: 'a-login', total: { total: 1200 } }, { id: 'x', total: { total: 5 } }], total: { total: 1205 }, hours: [] } as unknown as Usage
    expect(only({ kind: 'api', quota: null })).toMatchObject({ used_today: null })
    expect(only({ kind: 'api', quota: null }, { usage })).toMatchObject({ quotas: [], amount: null, used_today: 1200 })
  })

  it('is low and used up by the rule of the whole app, with the time it works again', () => {
    expect(only({ quota: quota({ remaining: 12, resets_at: later(40) }) }).state).toBe('low')
    const both = quota({ remaining: 0, resets_at: later(40) }, { kind: 'week', remaining: 0, resets_at: later(4000) })
    expect(only({ quota: both })).toMatchObject({ state: 'out', back_at: later(4000) })
    expect(only({ cooldown_until: later(15) })).toMatchObject({ state: 'out', back_at: later(15) })
  })

  it('says when somebody has to do something, and when it is off', () => {
    expect(only({ status: 'needs_login' }).state).toBe('signin')
    expect(only({ status: 'paused' }).state).toBe('off')
    expect(only({ proxy_id: 'p' }, { context: { proxies: new Map([['p', { state: 'down' }]]), lowPercent: 20, now: NOW } }).state).toBe('held')
  })

  it('is known by the window that uses it, and has the quota of the sign-in it uses', () => {
    const own = quota({ remaining: 33, resets_at: null })
    const accounts = [account('a', { logins: [{ account_id: 'a-login', quota: own } as Login] })]
    expect(content({ accounts, windows: [window('Shop', 'a-login')] }).accounts[0]).toMatchObject({ use: 'Shop', quotas: [{ left: 33 }] })
  })
})

describe('which accounts, and in which order', () => {
  const accounts = [account('paused', { status: 'paused' }), account('none', { quota: null }), account('plain'), account('late'), account('early')]

  it('has those in use first and paused ones last, else as in the list', () => {
    const windows = [window('1', 'late-login', { last_used_at: later(-1) }), window('2', 'early-login', { last_used_at: later(-90) })]
    const { accounts: list, in_use } = content({ accounts, windows })
    expect(list.map((a) => a.id)).toEqual(['late', 'early', 'plain', 'none', 'paused'])
    expect(in_use).toEqual(['late', 'early'])
  })

  it('does not move them when another one was used last', () => {
    const windows = [window('1', 'late-login', { last_used_at: later(-90) }), window('2', 'early-login', { last_used_at: later(-1) })]
    const { accounts: list, in_use } = content({ accounts, windows })
    expect(list.map((a) => a.id)).toEqual(['late', 'early', 'plain', 'none', 'paused'])
    expect(in_use).toEqual(['early', 'late'])
  })

  it('always has the one somebody chose for a card', () => {
    const many = Array.from({ length: 200 }, (_, i) => account(`a${i}`))
    // Also when it is off: its card says so instead of showing another one.
    many[198] = account('a198', { status: 'paused' })
    const { accounts: list } = content({ accounts: many, chosen: new Set(['a198', 'a199', 'auto']) })
    expect(list.slice(0, 2).map((a) => [a.id, a.state])).toEqual([['a198', 'off'], ['a199', 'ok']])
    expect(list.length).toBeLessThan(60)
  })
})

describe('windows', () => {
  const accounts = [account('a')]
  const source = (id: string, state: Source['state']) => ({ id, kind: 'window', state }) as Source

  it('has the open ones of this person, those that wait first, without anybody else’s', () => {
    const windows = [window('idle', 'a-login'), window('busy', 'a-login'), window('waits', 'a-login', { state: 'waiting' }), window('stopped', 'a-login', { state: 'stopped' }), window('other', 'x', { mine: false }), window('theirs', null, { theirs: true })]
    expect(content({ accounts, windows, sources: [source('idle', 'idle'), source('busy', 'busy')] }).windows).toEqual([
      { id: 'waits', name: 'waits', vendor: 'claude', account: 'a', state: 'waiting' },
      { id: 'busy', name: 'busy', vendor: 'claude', account: 'a', state: 'busy' },
      { id: 'idle', name: 'idle', vendor: 'claude', account: 'a', state: 'idle' },
    ])
  })

  it('names no account that this person cannot see', () => {
    expect(content({ windows: [window('w', 'somebody-elses')] })).toMatchObject({ windows: [{ account: null }], in_use: [] })
  })
})

describe('the rest', () => {
  it('knows no tokens before the usage is here, and none for who may not see it', () => {
    expect(content().tokens).toBeNull()
  })

  it('counts the day by hours, with what was heard since', () => {
    const hours = [100, 200, 50].map((total) => ({ total: { total } }))
    const usage = { by_account: [], total: { total: 350 }, hours } as unknown as Usage
    const { tokens } = content({ usage, extra: 25, minute: 25 })
    expect(tokens).toMatchObject({ today: 375, minute: 25, hour: 2 })
    expect(tokens!.hours).toHaveLength(24)
    expect(tokens!.hours.slice(0, 4)).toEqual([100, 200, 75, 0])
  })

  it('names the members of a pool by their accounts, and says when an empty one comes back', () => {
    const pool = { id: 'p', name: 'Pool', remaining: 64, next_account_id: 'a-login', pinned_account_id: null, earliest_return_at: null, members: [{ account_id: 'a-login', remaining: 81, paused: false }, { account_id: 'b', remaining: null, paused: true }] } as unknown as Pool
    expect(content({ accounts: [account('a')], pools: [pool] }).pools[0]).toEqual({ id: 'p', name: 'Pool', left: 64, next: 'a', back_at: null, members: [{ id: 'a', left: 81 }] })
    expect(content({ pools: [{ ...pool, remaining: 0, next_account_id: null, earliest_return_at: later(30) }] }).pools[0]).toMatchObject({ left: 0, next: null, back_at: later(30) })
  })

  it('says where a proxy leads, and nothing of its address', () => {
    const proxy = { id: 'p', name: 'Office', host: 'secret.example', username: 'me', state: 'changed', latency_ms: 128, exit: { country: 'US', city: 'Los Angeles', timezone: 'America/Los_Angeles', ip: '192.0.2.1' }, pending_exit: null } as unknown as Proxy
    expect(content({ proxies: [proxy] }).proxies[0]).toEqual({ id: 'p', name: 'Office', country: 'us', place: '美国 · 洛杉矶', ms: 128, state: 'held' })
    applyLanguage('en')
    expect(content({ proxies: [proxy] }).proxies[0]!.place).toBe('Los Angeles')
    expect(JSON.stringify(content({ proxies: [proxy] }))).not.toMatch(/secret|192\.0/)
  })

  it('has no e-mail address or key of an account', () => {
    const text = JSON.stringify(content({ accounts: [account('a', { email: 'me@example.com', key_hint: 'sk-…1234' })] }))
    expect(text).not.toMatch(/example\.com|1234/)
  })

  it('is never more than the app passes on', () => {
    const long = '很长的名字'.repeat(16)
    const accounts = Array.from({ length: 300 }, (_, i) => account(`${i}`.padStart(36, '0'), { name: long }))
    const windows = accounts.map((a) => window(a.id, a.logins[0]!.account_id, { name: long }))
    const pools = accounts.slice(0, 50).map((a) => ({ id: a.id, name: long, members: accounts.map((m) => ({ account_id: m.id })) }) as unknown as Pool)
    const size = new TextEncoder().encode(JSON.stringify(content({ accounts, windows, pools }))).length
    expect(size).toBeLessThan(MOST_BYTES)
  })
})

describe('beside the tray icon', () => {
  const chosen = { hover: true, beside: 'percent' } as const
  const glance = (facts: Partial<Facts>) => glanceOf({ ...content(facts), at: '' } as BoardContent, chosen, NOW)

  it('stands what the account in use has left', () => {
    expect(glance({ accounts: [account('a')] })).toEqual({ ...chosen, percent: 81, low: false, tooltip: 'ThingPrism · a 81%' })
    expect(glance({ accounts: [account('a', { quota: quota({ remaining: 6 }) })] })).toMatchObject({ percent: 6, low: true })
  })

  it('stands nothing when that is not known', () => {
    expect(glance({ accounts: [] })).toMatchObject({ percent: null, low: false, tooltip: 'ThingPrism' })
    expect(glance({ accounts: [account('a', { quota: null })] })).toMatchObject({ percent: null })
  })
})
