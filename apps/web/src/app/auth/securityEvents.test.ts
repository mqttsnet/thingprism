import { describe, expect, it } from 'vitest'

import { securityDetails, securitySource } from './securityEvents'

const event = (action: string, details: Record<string, unknown>) => ({ action, details })

describe('securityDetails', () => {
  it('describes sign-ins and failures', () => {
    expect(securityDetails(event('auth.login', { method: 'github', mfa: 'totp' }))).toBe('通过GitHub，两步验证用了验证器')
    expect(securityDetails(event('auth.login', { method: 'password', mfa: 'none' }))).toBe('通过密码')
    expect(securityDetails(event('auth.login_failed', { method: 'password', reason: 'unknown_email' }))).toBe('邮箱未注册')
    expect(securityDetails(event('auth.recovery_code_used', { left: 7 }))).toBe('还剩 7 个恢复码')
  })

  it('describes account changes', () => {
    expect(securityDetails(event('auth.password_changed', { signed_out: 2 }))).toBe('其他 2 台设备已退出登录')
    expect(securityDetails(event('auth.password_changed', { signed_out: 0 }))).toBe('')
    expect(securityDetails(event('auth.session_revoked', { others: true, count: 3 }))).toBe('退出了其他 3 台设备')
    expect(securityDetails(event('auth.identity_linked', { provider: 'github', label: 'me', matched_email: true }))).toBe(
      'GitHub me（邮箱相同，登录时自动绑定）',
    )
  })

  it('describes phones paired with a QR code', () => {
    const iphone = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 ThingPrismApp'
    expect(securityDetails(event('auth.login', { method: 'pairing', mfa: 'none' }))).toBe('通过手机扫码配对')
    expect(securityDetails(event('auth.pairing_code_created', { minutes: 10 }))).toBe('10 分钟内有效，只能用一次')
    expect(securityDetails(event('auth.pairing_failed', { reason: 'expired' }))).toBe('配对码已过期')
    expect(securityDetails(event('auth.session_revoked', { method: 'pairing', user_agent: iphone }))).toBe(
      '退出了配对的手机（手机 App · iOS）',
    )
    expect(securityDetails(event('admin.phone_access_changed', { enabled: true, port: 8736 }))).toBe('允许手机连接，端口 8736')
    expect(securityDetails(event('admin.phone_access_changed', { enabled: false, port: 8736 }))).toBe('不再允许手机连接')
  })

  it('describes what platform admins did', () => {
    expect(securityDetails(event('admin.user_updated', { status: 'disabled', platform_role: 'admin' }))).toBe('停用，设为平台管理员')
    expect(securityDetails(event('admin.user_updated', { platform_role: 'superadmin', cli: true }))).toBe(
      '设为超级管理员，在服务器命令行操作',
    )
    expect(securityDetails(event('admin.user_created', { platform_role: 'user' }))).toBe('')
    expect(
      securityDetails(
        event('admin.registration_changed', { mode: 'open', email_verification: false, approval_required: true, domains: ['example.com'] }),
      ),
    ).toBe('开放注册，不验证邮箱，需要审核，限 @example.com')
    expect(securityDetails(event('admin.registration_changed', { mode: 'closed', email_verification: false, domains: [] }))).toBe('不开放注册')
    expect(securityDetails(event('admin.signup_link_created', { note: '活动', max_uses: 10, days: null }))).toBe('「活动」，限 10 人，长期有效')
    expect(securityDetails(event('admin.signup_link_revoked', { note: '', used_count: 3 }))).toBe('已注册 3 人')
    expect(
      securityDetails(event('admin.workspace_plan_changed', { name: '项目', features: ['content', 'ai'], max_members: 3, max_accounts: null })),
    ).toBe('「项目」：内容创作、AI 助手与任务；成员 3 人，平台账号 不限')
    expect(securityDetails(event('admin.mfa_reset', { cli: true }))).toBe('在服务器命令行操作')
    expect(securityDetails(event('something.new', {}))).toBe('')
  })

  it('describes sign-ups', () => {
    expect(securityDetails(event('auth.registered', { method: 'form', link_id: 'x', pending: false }))).toBe(
      '通过注册表单（未验证邮箱），用了注册链接',
    )
    expect(securityDetails(event('auth.registered', { method: 'email_code', link_id: null, pending: true }))).toBe('通过邮箱验证码，等待审核')
    expect(securityDetails(event('auth.login_failed', { reason: 'pending' }))).toBe('账号等待审核')
  })
})

describe('securitySource', () => {
  it('joins the device and address', () => {
    expect(securitySource({ ip: '203.0.113.5', user_agent: 'Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0' })).toBe(
      'Firefox · Linux · 203.0.113.5',
    )
    expect(securitySource({ ip: null, user_agent: '' })).toBe('')
  })
})
