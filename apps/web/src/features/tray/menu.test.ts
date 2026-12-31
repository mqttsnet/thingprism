import { describe, expect, it } from 'vitest'

import type { Account } from '@/features/accounts/api'
import type { Instance } from '@/features/instances/api'
import type { Todo } from '@/features/notifications/todo'
import type { Pool } from '@/features/pools/api'
import { applyLanguage } from '@/shared/i18n/text'

import { trayContent, trayTarget, type TrayAccount, type TrayFacts } from './menu'

const quota = (remaining: number | null, amount: string | null = null) =>
  ({ windows: [{ kind: 'five_hour', scope: 'all', remaining, amount, resets_at: null }], source: '', observed_at: null, stale: false, error: null }) as Account['quota']
const account = (name: string, left: Account['quota']) => ({ name, quota: left, logins: [] })
const accounts: TrayFacts['accounts'] = new Map([
  ['a', account('公司', quota(81))],
  ['b', account('个人', quota(null))],
  ['c', account('DeepSeek', quota(null, '¥67'))],
])
const open = (id: string, change: Partial<Instance> = {}) =>
  ({ id, name: '商城后端', state: 'running', mine: true, account_id: null, active_account_id: 'a', pool_id: 'p', ...change }) as Instance
const pool = (id: string, change: Partial<Pool> = {}) =>
  ({ id, name: 'Codex 主力池', use: 'launch', provider: 'codex', remaining: 58, next_account_id: 'a', members: [{}], ...change }) as Pool
const waiting = { id: 't', title: { code: 'x', text: '「手机端」等你批准', params: {} } } as Todo

const nothing: TrayFacts = { todos: [], windows: [], accounts, pools: [], gateway: false }
const labels = (facts: Partial<TrayFacts>) => trayContent({ ...nothing, ...facts }).groups.map((g) => g.map((r) => r.label))

describe('the menu of the tray', () => {
  it('says what waits first, then what is open, then what can be opened', () => {
    const content = trayContent({ ...nothing, todos: [waiting], windows: [open('w')], pools: [pool('p')] })
    expect(content.groups).toEqual([
      [{ id: 'todo:t', label: '「手机端」等你批准' }],
      [{ id: null, label: '开着的窗口' }, { id: 'window:w', label: '商城后端 · 公司 · 81%' }],
      [{ id: null, label: '用号池开一个窗口' }, { id: 'pool:p', label: 'Codex 主力池 · 58%' }],
    ])
    expect(content.language).toBe('zh-CN')
  })

  it('has no empty groups', () => {
    expect(trayContent(nothing).groups).toEqual([])
    expect(labels({ windows: [open('w', { state: 'stopped' })], pools: [pool('p', { use: 'gateway' }), pool('q', { members: [] })] })).toEqual([])
  })

  it('never shows an unknown quota as zero, and says what a sum is', () => {
    expect(labels({ windows: [open('w', { active_account_id: 'b' }), open('v', { active_account_id: 'c' })] })[0]!.slice(1)).toEqual([
      '商城后端 · 个人 · 未知',
      '商城后端 · DeepSeek · 余额 ¥67',
    ])
    expect(labels({ pools: [pool('p', { remaining: null })] })[0]![1]).toBe('Codex 主力池 · 未知')
  })

  it('offers no pool that has nobody to start with', () => {
    const [group] = trayContent({ ...nothing, pools: [pool('p', { next_account_id: null, remaining: 0 })] }).groups
    expect(group![1]).toEqual({ id: null, label: 'Codex 主力池 · 现在没有能用的账号' })
  })

  it('leaves out the windows of others', () => {
    const content = trayContent({ ...nothing, windows: [open('w', { mine: false })] })
    expect(content.groups).toEqual([])
    expect(content.quitting).toBeNull()
  })

  it('asks before quitting only when something would be missed', () => {
    expect(trayContent(nothing).quitting).toBeNull()
    expect(trayContent({ ...nothing, windows: [open('w'), open('v', { state: 'launching' })] }).quitting?.text).toContain('有 2 个窗口')
    const both = trayContent({ ...nothing, windows: [open('w')], gateway: true }).quitting
    expect(both?.text.split('\n')).toHaveLength(2)
    applyLanguage('en')
    expect(trayContent({ ...nothing, windows: [open('w')] }).quitting?.text).toMatch(/^1 window is open/)
  })

  it('understands only its own rows', () => {
    expect(trayTarget('pool:1-2')).toEqual({ kind: 'pool', id: '1-2' })
    expect(trayTarget('wake:all')).toEqual({ kind: 'wake', id: 'all' })
    expect(trayTarget('switch:pool-9')).toEqual({ kind: 'switch', id: 'pool-9' })
    expect(trayTarget('unpin:pool-9')).toEqual({ kind: 'unpin', id: 'pool-9' })
    for (const row of ['', 'pool:', 'quit', 'shell:quit', 'other:1']) expect(trayTarget(row)).toBeNull()
  })

  it('offers quick cooldown recovery, pool switching and unpinning in the tray', () => {
    applyLanguage('zh-CN')
    const now = new Date('2026-12-30T12:00:00Z')
    const richAccounts = new Map<string, TrayAccount>([
      ['a', { ...account('主力A', quota(80)), cooldown_until: '2026-12-30T12:15:00Z' }],
      ['b', account('备用B', quota(90))],
    ])
    const gatewayPool = pool('gp', {
      name: 'API 池',
      use: 'gateway',
      next_account_id: 'a',
      pinned_account_id: null,
      members: [
        { account_id: 'a', state: 'using' } as Pool['members'][number],
        { account_id: 'b', state: 'idle' } as Pool['members'][number],
      ],
    })
    const pinnedPool = pool('pp', {
      name: '固定池',
      use: 'gateway',
      next_account_id: 'b',
      pinned_account_id: 'b',
      members: [{ account_id: 'b', state: 'using' } as Pool['members'][number]],
    })
    const content = trayContent({ ...nothing, accounts: richAccounts, pools: [gatewayPool, pinnedPool], now })
    expect(content.groups).toEqual([
      [
        { id: null, label: '快捷切号与恢复' },
        { id: 'wake:all', label: '解除冷却（1 个账号）' },
        { id: 'switch:gp', label: '切换下一主力 · API 池（当前 主力A）' },
        { id: 'unpin:pp', label: '恢复自动选号 · 固定池（已固定 备用B）' },
      ],
    ])
  })
})
