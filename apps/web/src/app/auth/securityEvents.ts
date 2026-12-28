import type { Schemas } from '@/shared/api/client'
import { hasText, listText, t } from '@/shared/i18n/text'
import { describeUserAgent } from '@/shared/lib/userAgent'

import { PROVIDER_NAMES, type OAuthProvider } from './oauth'

export type SecurityEvent = Schemas['SecurityEventOut']
type Details = Record<string, unknown>

const text = (value: unknown) => (typeof value === 'string' ? value : '')
/** The word for a value the server knows by a code; the code itself when it is a new one. */
const word = (group: string, value: unknown) => {
  const key = `securityEvent.${group}.${text(value)}`
  return hasText(key) ? t(key) : text(value)
}
const say = (key: string, params = {}) => t(`securityEvent.${key}`, params)
const provider = (d: Details) => `${PROVIDER_NAMES[text(d.provider) as OAuthProvider] ?? text(d.provider)} ${text(d.label)}`.trim()
const becomes = (d: Details) => say('becomes', { role: t(`platformRoles.${text(d.platform_role)}`) })
const commandLine = (d: Details) => d.cli && say('commandLine')
const othersOut = (d: Details) => typeof d.signed_out === 'number' && d.signed_out > 0 && say('othersOut', { count: d.signed_out })
const quoted = (value: unknown) => text(value) && say('quoted', { name: text(value) })

/** What a workspace may do: 「账号与工作，成员 3 人，账号不限」. */
function plan(d: Details): string[] {
  const features = Array.isArray(d.features) ? (d.features as string[]).map((f) => t(`features.${f}`)) : []
  return [
    listText(features) || say('noFeatures'),
    typeof d.max_members === 'number' ? say('members', { count: d.max_members }) : say('membersFree'),
    typeof d.max_accounts === 'number' ? say('accounts', { count: d.max_accounts }) : say('accountsFree'),
  ]
}

function registration(d: Details): (string | false)[] {
  const domains = Array.isArray(d.domains) ? (d.domains as string[]) : []
  return [
    word('mode', d.mode),
    d.mode !== 'closed' && d.email_verification === false && say('noVerification'),
    d.mode === 'open' && !!d.approval_required && say('needsApproval'),
    domains.length > 0 && say('onlyDomains', { domains: listText(domains.map((x) => `@${x}`)) }),
  ]
}

/** What each kind of entry says beyond its name, piece by piece. */
const PIECES: Record<string, (d: Details) => unknown[]> = {
  'auth.login': (d) => [word('method', d.method), d.mfa !== 'none' && word('factor', d.mfa)],
  'auth.login_failed': (d) => [word('reason', d.reason)],
  'auth.recovery_code_used': (d) => [say('codesLeft', { count: Number(d.left) })],
  'auth.password_changed': (d) => [othersOut(d)],
  'auth.password_chosen': (d) => [othersOut(d)],
  'auth.mfa_enabled': (d) => [othersOut(d)],
  'auth.session_revoked': (d) => [
    d.others ? say('signedOutOthers', { count: Number(d.count) }) : say('signedOut', { device: describeUserAgent(text(d.user_agent)) }),
  ],
  'auth.identity_linked': (d) => [provider(d), d.matched_email && say('sameEmail')],
  'auth.identity_unlinked': (d) => [provider(d)],
  'auth.registered': (d) => [word('method', d.method), d.link_id && say('byLink'), d.pending && say('waits')],
  'admin.user_created': (d) => [d.platform_role && d.platform_role !== 'user' && becomes(d)],
  'admin.user_updated': (d) => [
    d.status && word('status', d.status),
    d.platform_role && becomes(d),
    text(d.display_name) && say('renamed', { name: text(d.display_name) }),
    commandLine(d),
  ],
  'admin.password_reset': (d) => [d.status === 'active' && say('alsoEnabled'), commandLine(d)],
  'admin.registration_changed': registration,
  'admin.signup_link_created': (d) => [
    quoted(d.note),
    typeof d.max_uses === 'number' ? say('upTo', { count: d.max_uses }) : say('anyNumber'),
    typeof d.days === 'number' ? say('forDays', { count: d.days }) : say('forever'),
  ],
  'admin.signup_link_revoked': (d) => [quoted(d.note), say('joined', { count: Number(d.used_count ?? 0) })],
  'admin.workspace_created': (d) => [quoted(d.name)],
  'admin.workspace_plan_changed': (d) => [quoted(d.name), ...plan(d)],
  'admin.workspace_defaults_changed': plan,
  'admin.mfa_reset': (d) => [commandLine(d)],
}

/** One line about what an entry of the security log means, beyond its name. */
export function securityDetails(event: Pick<SecurityEvent, 'action' | 'details'>): string {
  const pieces = PIECES[event.action]?.(event.details as Details) ?? []
  return pieces.filter(Boolean).join(' · ')
}

/** Where an entry came from: 「Chrome · macOS · 203.0.113.5」. */
export function securitySource(event: Pick<SecurityEvent, 'ip' | 'user_agent'>): string {
  return [event.user_agent ? describeUserAgent(event.user_agent) : '', event.ip ?? ''].filter(Boolean).join(' · ')
}
