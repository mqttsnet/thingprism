import type { Schemas } from '@/shared/api/client'
import { describeUserAgent } from '@/shared/lib/userAgent'

import { PROVIDER_NAMES, type OAuthProvider } from './oauth'

export type SecurityEvent = Schemas['SecurityEventOut']

const METHODS: Record<string, string> = {
  password: '密码',
  google: 'Google',
  github: 'GitHub',
  setup: '首次初始化',
  register: '注册',
  email_code: '邮箱验证码',
  invitation: '邀请链接',
}
const FACTORS: Record<string, string> = { totp: '验证器', recovery: '恢复码' }
const REASONS: Record<string, string> = {
  wrong_password: '密码不正确',
  unknown_email: '邮箱未注册',
  disabled: '用户已停用',
}

const text = (value: unknown) => (typeof value === 'string' ? value : '')
const method = (value: unknown) => METHODS[text(value)] ?? text(value)
const provider = (value: unknown) => PROVIDER_NAMES[text(value) as OAuthProvider] ?? text(value)
const signedOut = (value: unknown) => (typeof value === 'number' && value > 0 ? `其他 ${value} 台设备已退出登录` : '')

/** One line about what a security-log entry means, beyond its action label. */
export function securityDetails(event: Pick<SecurityEvent, 'action' | 'details'>): string {
  const d = event.details as Record<string, unknown>
  switch (event.action) {
    case 'auth.login': {
      const factor = FACTORS[text(d.mfa)]
      return [`通过${method(d.method)}`, factor ? `两步验证用了${factor}` : ''].filter(Boolean).join('，')
    }
    case 'auth.login_failed':
      return REASONS[text(d.reason)] ?? ''
    case 'auth.recovery_code_used':
      return `还剩 ${String(d.left)} 个恢复码`
    case 'auth.password_changed':
    case 'auth.mfa_enabled':
      return signedOut(d.signed_out)
    case 'auth.session_revoked':
      return d.others ? `退出了其他 ${String(d.count)} 台设备` : `退出了 ${describeUserAgent(text(d.user_agent))}`
    case 'auth.identity_linked':
      return `${provider(d.provider)} ${text(d.label)}${d.matched_email ? '（邮箱相同，登录时自动绑定）' : ''}`
    case 'auth.identity_unlinked':
      return `${provider(d.provider)} ${text(d.label)}`
    case 'auth.registered':
      return `通过${method(d.method)}`
    case 'admin.user_created':
      return d.is_superadmin ? '设为超级管理员' : ''
    case 'admin.user_updated': {
      const parts: string[] = []
      if (d.is_active === false) parts.push('停用')
      if (d.is_active === true) parts.push('启用')
      if (d.is_superadmin === true) parts.push('设为超级管理员')
      if (d.is_superadmin === false) parts.push('取消超级管理员')
      if (typeof d.display_name === 'string') parts.push(`改名为「${d.display_name}」`)
      return parts.join('，')
    }
    case 'admin.registration_changed': {
      const domains = Array.isArray(d.domains) ? (d.domains as string[]) : []
      return `${d.open ? '开放注册' : '关闭注册'}${domains.length ? `，限 ${domains.map((x) => `@${x}`).join('、')}` : ''}`
    }
    case 'admin.mfa_reset':
      return d.cli ? '在服务器命令行操作' : ''
    default:
      return ''
  }
}

/** Where an entry came from: 「Chrome · macOS · 203.0.113.5」. */
export function securitySource(event: Pick<SecurityEvent, 'ip' | 'user_agent'>): string {
  return [event.user_agent ? describeUserAgent(event.user_agent) : '', event.ip ?? ''].filter(Boolean).join(' · ')
}
