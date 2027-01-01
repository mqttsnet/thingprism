import { describe, expect, it } from 'vitest'

import { maskEmail } from '@/shared/lib/email'

import type { Account, QuotaWindow } from './api'
import { isQuotaHint, leadWindow, leftText, tightest, windowValue } from './quota'
import { accountHint, accountState, needsAttention, shareAddress, stateText, usable, type StateContext } from './state'

const now = new Date('2026-12-27T10:00:00Z')
const context: StateContext = { proxies: new Map([['down', { state: 'down' }], ['moved', { state: 'changed' }]]), lowPercent: 20, now }

const quotaWindow = (kind: QuotaWindow['kind'], remaining: number | null, amount: string | null = null): QuotaWindow => ({
  kind,
  scope: 'all',
  remaining,
  amount,
  resets_at: null,
})

function account(change: Partial<Account> = {}, windows: QuotaWindow[] | null = [quotaWindow('five_hour', 81), quotaWindow('week', 62)]): Account {
  return {
    id: 'a',
    provider: 'x',
    kind: 'tool',
    vendor_id: 'v',
    logins: [],
    name: '工作',
    email: 'chen.wei@example.com',
    plan: null,
    expires_on: null,
    tags: [],
    note: '',
    status: 'ok',
    status_reason: null,
    is_default: false,
    pool_id: null,
    proxy_id: null,
    device_id: null,
    timezone: null,
    locale: null,
    cli_timezone: false,
    quota: windows && { windows, source: 'official', observed_at: now.toISOString(), stale: false, error: null },
    cooldown_until: null,
    cooldown_reason: null,
    key_hint: null,
    base_url: null,
    has_otp: false,
    identity_hint: null,
    environment_note: null,
    last_used_at: null,
    created_at: now.toISOString(),
    share: { skills: true, mcp: true, history: false },
    options: {},
    ...change,
  } as Account
}

describe('accountState', () => {
  const code = (a: Account) => accountState(a, context).code

  it('names the most pressing thing first', () => {
    expect(code(account())).toBe('ok')
    expect(code(account({ status: 'paused', proxy_id: 'down' }))).toBe('paused')
    expect(code(account({ status: 'needs_login', proxy_id: 'down' }))).toBe('needs_login')
    expect(code(account({ proxy_id: 'down' }))).toBe('proxy_down')
    // Withdrawn by an admin: the member no longer has the proxy in the list, and is not told "direct".
    const withdrawn = account({ status: 'unknown', proxy_id: 'gone', status_reason: { code: 'proxy_not_shared', text: '', params: {} } })
    expect([code(withdrawn), needsAttention(withdrawn, context)]).toEqual(['proxy_gone', true])
    expect(stateText(accountState(account({ proxy_id: 'moved' }), context))).toBe('出口变了')
    expect(stateText(accountState(account({ cooldown_until: '2026-12-27T10:11:30Z' }), context))).toBe('12 分钟后再用')
    expect(code(account({ cooldown_until: '2026-12-27T09:59:00Z' }))).toBe('ok')
  })

  it('goes by the tightest window', () => {
    expect(code(account({}, [quotaWindow('five_hour', 81), quotaWindow('week', 19)]))).toBe('low')
    expect(code(account({}, [quotaWindow('five_hour', 0), quotaWindow('week', 90)]))).toBe('used_up')
  })

  it('never takes unknown for empty', () => {
    expect(code(account({}, null))).toBe('ok')
    expect(code(account({}, [quotaWindow('credits', null, '¥67')]))).toBe('ok')
    expect(tightest(account({}, null))).toBeNull()
  })

  it('knows who can start and who needs somebody', () => {
    expect(usable(account(), context)).toBe(true)
    expect(usable(account({ status: 'paused' }), context)).toBe(false)
    // A tool somebody added: only the tool itself knows who is signed in, which is no reason to wait.
    const added = account({ status: 'unknown', provider: 'custom:1' }, null)
    expect([code(added), usable(added, context), needsAttention(added, context)]).toEqual(['inside', true, false])
    expect(needsAttention(account({ status: 'paused', expires_on: '2026-12-28' }), context)).toBe(false)
    // Taken to another computer on purpose.
    const moved = account({ status: 'needs_login', status_reason: { code: 'signed_in_elsewhere', text: '搬走了', params: {} } })
    expect(needsAttention(moved, context)).toBe(false)
    expect(stateText(accountState(moved, context), moved)).toBe('搬走了')
    // Packed for it, or about to be put back: nothing starts with it either.
    for (const code of ['moving_away', 'moving_back']) {
      const packed = account({ status: 'needs_login', status_reason: { code, text: '等着搬', params: {} } })
      expect(accountState(packed, context).code).toBe('moved')
      expect(usable(packed, context)).toBe(false)
    }
    expect(needsAttention(account({ expires_on: '2026-12-29' }), context)).toBe(true)
    expect(needsAttention(account({ cooldown_until: '2026-12-27T10:11:30Z' }), context)).toBe(false)
  })
})

describe('quota texts', () => {
  it('shows a balance as the vendor wrote it, and says when nothing is known', () => {
    expect(leftText(account())).toBe('剩余 81%')
    expect(leftText(account({}, [quotaWindow('credits', 67, '¥67')]))).toBe('余额 ¥67')
    expect(leftText(account({}, null))).toBe('额度未知')
    expect(windowValue(quotaWindow('week', null))).toBe('未知')
  })

  it('leads with a window that has a number', () => {
    expect(leadWindow(account({}, [quotaWindow('five_hour', null), quotaWindow('week', 40)]))?.kind).toBe('week')
  })
})

describe('who it is', () => {
  it('hides the middle of an e-mail address', () => {
    expect(maskEmail('chen.wei@example.com')).toBe('ch•••@example.com')
    expect(maskEmail('a@example.com')).toBe('a•••@example.com')
    expect(accountHint({ id: '1', email: null, key_hint: 'sk-…a91f', plan: null }, true)).toBe('sk-…a91f')
  })
})

describe('why there is no newer reading of a quota', () => {
  it('is a hint where the tool tells it only while it is used, and a fault otherwise', () => {
    expect(isQuotaHint({ code: 'quota_when_used' })).toBe(true)
    expect(isQuotaHint({ code: 'quota_when_asked' })).toBe(true)
    expect(isQuotaHint({ code: 'quota_asked_lately' })).toBe(true)
    expect(isQuotaHint({ code: 'quota_way_off' })).toBe(true)
    expect(isQuotaHint({ code: 'vendor_unreachable' })).toBe(false)
  })
})

describe('one address in several workspaces', () => {
  const account = (id: string, email: string | null, more: object = {}) =>
    ({ id, email, key_hint: null, vendor_id: 'v', vendor_workspace: null, plan: null, ...more }) as unknown as Account

  it('tells them apart only where there are two', () => {
    const own = account('1', 'Me@example.com', { plan: 'Plus' })
    const company = account('2', 'me@example.com', { vendor_workspace: '某某公司', plan: 'Business' })
    const other = account('3', 'you@example.com', { vendor_workspace: '某某公司' })
    const elsewhere = account('4', 'me@example.com', { vendor_id: 'w', plan: 'Pro' })
    const shared = shareAddress([own, company, other, elsewhere, account('5', null), account('6', null)])
    expect([...shared].sort()).toEqual(['1', '2'])
    expect(accountHint(own, false, shared)).toBe('Plus · Me@example.com')
    expect(accountHint(company, false, shared)).toBe('某某公司 · me@example.com')
    expect(accountHint(other, false, shared)).toBe('you@example.com')
    expect(accountHint(company, false)).toBe('me@example.com')
  })
})
