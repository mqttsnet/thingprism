import { describe, expect, it } from 'vitest'

import { applyLanguage } from '@/shared/i18n/text'
import { spanText } from '@/shared/lib/time'

import type { BoardAccount, BoardContent } from '../content'
import { sampleContent } from '../sample'
import { accountOf, backText, comparable, countdown, levelOf, nextReset, proxyOf, standingOf, tokenParts } from './figures'
import { deedOf } from './kinds'

const NOW = new Date('2027-01-01T10:00:00Z')
const later = (minutes: number) => new Date(NOW.getTime() + minutes * 60_000).toISOString()
const content = (change: Partial<BoardContent> = {}): BoardContent => ({ ...sampleContent('zh-CN', NOW), ...change })
const account = (change: Partial<BoardAccount> = {}): BoardAccount => ({ ...sampleContent('zh-CN', NOW).accounts[0]!, ...change })

describe('counting down', () => {
  it('says how long in as few words as it takes', () => {
    expect(spanText(later(40), NOW)).toBe('40 分钟')
    expect(spanText(later(134), NOW)).toBe('2 小时 14 分')
    expect(spanText(later(120), NOW)).toBe('2 小时')
    expect(spanText(later(11 * 60 + 20), NOW)).toBe('11 小时')
    expect(spanText(later(4300), NOW)).toBe('3 天')
    applyLanguage('en')
    expect(backText(later(134), NOW)).toBe('Resets in 2 h 14 min')
  })

  it('does not count below nothing', () => {
    expect(spanText(later(-5), NOW)).toBeNull()
    expect(backText(later(0), NOW)).toBe('马上恢复')
    expect(backText(null, NOW)).toBe('')
    expect(countdown(later(-5), NOW)).toEqual({ value: '0', unit: '分钟' })
  })

  it('goes from minutes over hours to days', () => {
    expect(countdown(later(40), NOW)).toEqual({ value: '40', unit: '分钟' })
    expect(countdown(later(60), NOW)).toEqual({ value: '1', unit: '小时' })
    expect(countdown(later(95), NOW)).toEqual({ value: '1.6', unit: '小时' })
    expect(countdown(later(3 * 24 * 60), NOW)).toEqual({ value: '3', unit: '天' })
  })
})

describe('what is said of an account', () => {
  const say = (change: Partial<BoardAccount>) => standingOf(account(change), 20, NOW)
  const quota = (left: number) => [{ label: '5 小时', title: '5 小时额度', left, resets_at: later(40) }]

  it('names the quota as long as there is enough of it', () => {
    expect(say({})).toMatchObject({ value: '81', unit: '%', level: 'plain', note: '5 小时额度', pressing: false })
  })

  it('says when there is more once little is left', () => {
    expect(say({ state: 'low', quotas: quota(12) })).toMatchObject({ level: 'low', note: '40 分钟后恢复', pressing: true })
    expect(say({ state: 'out', quotas: quota(0), back_at: later(90) })).toMatchObject({ level: 'out', left: 0, note: '1 小时 30 分后恢复' })
  })

  it('goes by the week once that is nearly over, however full the five hours are', () => {
    const week = { label: '本周', title: '本周额度', left: 4, resets_at: later(4300) }
    expect(say({ state: 'low', quotas: [...quota(90), week] })).toMatchObject({ value: '4', level: 'low', note: '3 天后恢复' })
  })

  it('says what somebody has to do before anything else', () => {
    expect(say({ state: 'signin', quotas: quota(12) })).toMatchObject({ note: '需要重新登录', pressing: true })
    expect(say({ state: 'held' })).toMatchObject({ note: '代理不可用', pressing: true })
    expect(say({ state: 'off' })).toMatchObject({ note: '已停用', pressing: false })
  })

  it('has the balance of an API account, or what it used, where others have a quota', () => {
    expect(say({ quotas: [], amount: '¥67.20' })).toMatchObject({ left: null, value: '¥67.20', unit: '', note: '余额' })
    expect(say({ quotas: [], used_today: 1_240_000 })).toMatchObject({ left: null, value: '1.2', unit: 'M', note: '今天用了' })
  })

  it('never makes nothing out of not knowing', () => {
    expect(say({ quotas: [] })).toMatchObject({ left: null, value: '—', note: '额度未知', pressing: false })
    expect(levelOf(null, 20)).toBe('plain')
    expect(levelOf(0, 20)).toBe('out')
  })
})

describe('which one a card is about', () => {
  it('follows the account in use', () => {
    expect(accountOf(content(), 'auto')?.id).toBe('office')
    expect(accountOf(content({ in_use: ['main'] }), 'auto')?.id).toBe('main')
    expect(accountOf(content(), 'assistant')?.id).toBe('assistant')
  })

  it('takes the one in use when the chosen one is gone, and none without accounts', () => {
    expect(accountOf(content(), 'deleted')?.id).toBe('office')
    expect(accountOf(content({ accounts: [], in_use: [] }), 'auto')).toBeUndefined()
  })

  it('shows a paused account only where it was chosen', () => {
    const accounts = [account({ id: 'off', state: 'off' }), account({ id: 'on' })]
    expect(comparable(content({ accounts })).map((a) => a.id)).toEqual(['on'])
    expect(accountOf(content({ accounts, in_use: [] }), 'auto')?.id).toBe('on')
    expect(accountOf(content({ accounts }), 'off')?.state).toBe('off')
  })

  it('takes the proxy of the account in use', () => {
    const [proxy] = content().proxies
    const proxies = [{ ...proxy!, id: 'other' }, proxy!]
    expect(proxyOf(content({ proxies }), 'auto')?.id).toBe('proxy')
    expect(proxyOf(content({ proxies }), 'other')?.id).toBe('other')
    expect(proxyOf(content({ proxies: [] }), 'auto')).toBeUndefined()
  })

  it('counts down to the quota that comes back first, and to none that is full', () => {
    expect(nextReset(content(), NOW)?.account.id).toBe('own')
    const full = account({ quotas: [{ label: '', title: '', left: 100, resets_at: later(10) }] })
    expect(nextReset(content({ accounts: [full] }), NOW)).toBeNull()
    expect(nextReset(content({ accounts: [account({ state: 'off' })] }), NOW)).toBeNull()
  })

  it('leads a click there', () => {
    const item = { id: 'a', kind: 'quota', size: 's', of: 'auto', draw: 'ring' } as const
    expect(deedOf(item, content(), NOW)).toBe('account:office')
    expect(deedOf({ ...item, kind: 'reset' }, content(), NOW)).toBe('account:own')
    expect(deedOf({ ...item, kind: 'work', size: 'm' }, content(), NOW)).toBeNull()
    expect(deedOf(item, content({ accounts: [], in_use: [] }), NOW)).toBe('page:accounts')
  })
})

it('sets the unit of a count apart', () => {
  expect(tokenParts(812)).toEqual({ value: '812', unit: '' })
  expect(tokenParts(18_400_000)).toEqual({ value: '18.4', unit: 'M' })
})
