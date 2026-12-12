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

  it('describes what super admins did', () => {
    expect(securityDetails(event('admin.user_updated', { is_active: false, is_superadmin: true }))).toBe('停用，设为超级管理员')
    expect(securityDetails(event('admin.registration_changed', { open: true, domains: ['example.com'] }))).toBe(
      '开放注册，限 @example.com',
    )
    expect(securityDetails(event('admin.mfa_reset', { cli: true }))).toBe('在服务器命令行操作')
    expect(securityDetails(event('something.new', {}))).toBe('')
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
