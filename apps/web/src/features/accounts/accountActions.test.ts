import { describe, expect, it } from 'vitest'

import { channelInfo } from '@/features/channels/api'

import { actionMenu, checkBlocked, nextStep } from './accountActions'
import { account } from './testAccount'
import { checkOutcome } from './useLoginCheck'

const operator = { isAdmin: false, canOperate: true }
const keys = (items: { key: string }[]) => items.map((i) => i.key)

describe('login checks', () => {
  it('can be started on an idle account with an online runner', () => {
    expect(checkBlocked(account())).toBeNull()
    expect(checkBlocked(account({ checking: true }))).toBe('正在检查')
    expect(checkBlocked(account({ status: 'disabled' }))).toBe('账号已停用')
    expect(checkBlocked(account({}, { runner_online: false }))).toContain('离线')
    expect(checkBlocked(account({ lease: { holder_kind: 'job', holder_id: 'j', holder_user_name: null, acquired_at: '2026-12-01T00:00:00Z', expires_at: null } }))).toContain(
      '使用中',
    )
  })

  it('are offered to members who may use the account, next to its details', () => {
    expect(keys(actionMenu(account(), operator)).slice(0, 2)).toEqual(['details', 'check'])
    expect(keys(actionMenu(account({ can_use: false }), operator))).toEqual(['details'])
    const busy = actionMenu(account({ checking: true }), operator).find((i) => i.key === 'check')
    expect(busy).toMatchObject({ disabled: true, label: '正在检查登录…' })
  })

  it('say what they found', () => {
    expect(checkOutcome('主号', { status: 'closed', logged_in: true, end_reason: '登录正常' })).toEqual({ tone: 'success', text: '「主号」登录正常' })
    expect(checkOutcome('主号', { status: 'closed', logged_in: false, end_reason: '登录已失效' }).tone).toBe('warning')
    expect(checkOutcome('主号', { status: 'closed', logged_in: null, end_reason: '平台要求验证' }).text).toBe('「主号」平台要求验证')
    expect(checkOutcome('主号', { status: 'failed', logged_in: null, end_reason: '代理不可用：超时' })).toEqual({
      tone: 'error',
      text: '「主号」检查没有完成：代理不可用：超时',
    })
  })
})

describe('accounts published through official APIs', () => {
  const official = (over: Parameters<typeof account>[0] = {}) =>
    account({ platform: 'facebook', official: true, status: 'logged_out', status_label: '未授权', ...over }, { runner_id: null, runner_online: false })
  const app = { platform: 'facebook', name: 'Facebook', auth: 'oauth', configured: true, client_id: 'c', secret_hint: '…1', scopes: [], console: '', pulls_media: false, targets: '主页' }
  const connection = {
    account_id: 'a1',
    platform: 'facebook',
    name: '樱花旅行',
    targets: [{ id: 'p1', name: '樱花旅行主页' }],
    target_id: null as string | null,
    expires_at: null,
    connected_at: '2026-12-01T00:00:00Z',
    refresh_error: null,
  }

  it('are authorized instead of logged in, and have no browser to check', () => {
    expect(nextStep(official(), operator)).toEqual({ label: '授权', event: 'connect', blocked: null })
    expect(checkBlocked(official())).toContain('官方接口')
    expect(keys(actionMenu(official(), operator))).toEqual(['details', 'connect', 'pause'])
    expect(keys(actionMenu(official(), { isAdmin: true, canOperate: true }))).not.toContain('environment')
  })

  it('ask for a page or board before they can publish', () => {
    const info = channelInfo(connection, app)
    expect(info.gap).toBe('还没有选择发布到哪个主页')
    expect(nextStep(official({ status: 'active' }), operator, info)).toEqual({ label: '选择主页', event: 'target', blocked: null })
    const chosen = channelInfo({ ...connection, target_id: 'p1' }, app)
    expect(chosen.target).toBe('樱花旅行主页')
    expect(nextStep(official({ status: 'active' }), operator, chosen)).toBeNull()
    expect(keys(actionMenu(official({ status: 'active' }), operator, chosen))).toEqual(['details', 'connect', 'target', 'pause', 'disconnect'])
  })
})
