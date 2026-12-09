import { describe, expect, it } from 'vitest'

import { actionMenu, checkBlocked } from './accountActions'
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
