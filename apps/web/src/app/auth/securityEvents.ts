import type { Schemas } from '@/shared/api/client'
import { describeUserAgent } from '@/shared/lib/userAgent'

import { PLATFORM_ROLE_LABELS, type PlatformRole } from '../navigation'
import { FEATURE_LABELS, type Feature } from '../workspaceFeatures'

import { PROVIDER_NAMES, type OAuthProvider } from './oauth'

export type SecurityEvent = Schemas['SecurityEventOut']

const METHODS: Record<string, string> = {
  password: '密码',
  google: 'Google',
  github: 'GitHub',
  setup: '首次初始化',
  register: '注册',
  email_code: '邮箱验证码',
  form: '注册表单（未验证邮箱）',
  invitation: '邀请链接',
  pairing: '手机扫码配对',
}
const FACTORS: Record<string, string> = { totp: '验证器', recovery: '恢复码' }
const REASONS: Record<string, string> = {
  wrong_password: '密码不正确',
  unknown_email: '邮箱未注册',
  disabled: '用户已停用',
  pending: '账号等待审核',
}
const PAIRING_FAILURES: Record<string, string> = {
  unknown: '配对码不对',
  used: '配对码已经用过',
  expired: '配对码已过期',
  disabled: '用户已停用',
}
const MODES: Record<string, string> = { closed: '不开放注册', invite: '凭注册链接注册', open: '开放注册' }
const STATUSES: Record<string, string> = { active: '启用', disabled: '停用' }

const text = (value: unknown) => (typeof value === 'string' ? value : '')
const method = (value: unknown) => METHODS[text(value)] ?? text(value)
const provider = (value: unknown) => PROVIDER_NAMES[text(value) as OAuthProvider] ?? text(value)
const role = (value: unknown) => PLATFORM_ROLE_LABELS[text(value) as PlatformRole] ?? text(value)
const cli = (d: Record<string, unknown>) => (d.cli ? '在服务器命令行操作' : '')
const limit = (value: unknown, unit: string) => (typeof value === 'number' ? `${value} ${unit}` : '不限')
/** 「内容创作、AI 助手与任务；成员 3 人，平台账号不限」 */
function plan(d: Record<string, unknown>): string {
  const features = Array.isArray(d.features) ? (d.features as Feature[]).map((f) => FEATURE_LABELS[f] ?? f) : []
  return `${features.join('、') || '不开通任何功能'}；成员 ${limit(d.max_members, '人')}，平台账号 ${limit(d.max_accounts, '个')}`
}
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
      if (d.others) return `退出了其他 ${String(d.count)} 台设备`
      return d.method === 'pairing' ? `退出了配对的手机（${describeUserAgent(text(d.user_agent))}）` : `退出了 ${describeUserAgent(text(d.user_agent))}`
    case 'auth.pairing_code_created':
      return typeof d.minutes === 'number' ? `${d.minutes} 分钟内有效，只能用一次` : ''
    case 'auth.pairing_failed':
      return PAIRING_FAILURES[text(d.reason)] ?? ''
    case 'auth.identity_linked':
      return `${provider(d.provider)} ${text(d.label)}${d.matched_email ? '（邮箱相同，登录时自动绑定）' : ''}`
    case 'auth.identity_unlinked':
      return `${provider(d.provider)} ${text(d.label)}`
    case 'auth.registered':
      return [`通过${method(d.method)}`, d.link_id ? '用了注册链接' : '', d.pending ? '等待审核' : ''].filter(Boolean).join('，')
    case 'admin.user_created':
      return d.platform_role && d.platform_role !== 'user' ? `设为${role(d.platform_role)}` : ''
    case 'admin.user_updated': {
      const parts: string[] = []
      if (typeof d.status === 'string') parts.push(STATUSES[d.status] ?? d.status)
      if (typeof d.platform_role === 'string') parts.push(`设为${role(d.platform_role)}`)
      if (typeof d.display_name === 'string') parts.push(`改名为「${d.display_name}」`)
      return [...parts, cli(d)].filter(Boolean).join('，')
    }
    case 'admin.password_reset':
      return [d.status === 'active' ? '同时启用了账号' : '', cli(d)].filter(Boolean).join('，')
    case 'admin.registration_changed': {
      const domains = Array.isArray(d.domains) ? (d.domains as string[]) : []
      return [
        MODES[text(d.mode)] ?? text(d.mode),
        d.mode !== 'closed' && d.email_verification === false ? '不验证邮箱' : '',
        d.mode === 'open' && d.approval_required ? '需要审核' : '',
        domains.length ? `限 ${domains.map((x) => `@${x}`).join('、')}` : '',
      ]
        .filter(Boolean)
        .join('，')
    }
    case 'admin.signup_link_created':
      return [
        text(d.note) ? `「${text(d.note)}」` : '',
        typeof d.max_uses === 'number' ? `限 ${d.max_uses} 人` : '人数不限',
        typeof d.days === 'number' ? `${d.days} 天有效` : '长期有效',
      ]
        .filter(Boolean)
        .join('，')
    case 'admin.signup_link_revoked':
      return [text(d.note) ? `「${text(d.note)}」` : '', `已注册 ${String(d.used_count ?? 0)} 人`].filter(Boolean).join('，')
    case 'admin.workspace_created':
      return `「${text(d.name)}」`
    case 'admin.workspace_plan_changed':
      return `「${text(d.name)}」：${plan(d)}`
    case 'admin.workspace_defaults_changed':
      return plan(d)
    case 'admin.mfa_reset':
      return cli(d)
    case 'admin.phone_access_changed':
      return d.enabled ? `允许手机连接，端口 ${String(d.port)}` : '不再允许手机连接'
    default:
      return ''
  }
}

/** Where an entry came from: 「Chrome · macOS · 203.0.113.5」. */
export function securitySource(event: Pick<SecurityEvent, 'ip' | 'user_agent'>): string {
  return [event.user_agent ? describeUserAgent(event.user_agent) : '', event.ip ?? ''].filter(Boolean).join(' · ')
}
