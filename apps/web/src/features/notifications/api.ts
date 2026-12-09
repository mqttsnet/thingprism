import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type MailSettings = Schemas['MailSettingsOut']
export type MailSettingsIn = Schemas['MailSettingsIn']
export type OutboundMail = Schemas['OutboundMailOut']
export type MailDelivery = Schemas['MailDelivery']
export type NotificationPreferences = Schemas['NotificationPreferences']
export type Category = Schemas['Category']

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

export const DELIVERY_STATUS: Record<MailDelivery['status'], { label: string; tone: 'success' | 'default' | 'warning' | 'error' | 'info' }> = {
  queued: { label: '等待发送', tone: 'info' },
  sending: { label: '发送中', tone: 'info' },
  sent: { label: '已发送', tone: 'success' },
  failed: { label: '发送失败', tone: 'error' },
}

export const MAIL_KINDS: Record<string, string> = { invitation: '邀请', digest: '通知' }

/** Common mailbox providers: choosing one fills in the server, port and encryption. */
export const MAIL_PRESETS = [
  { key: 'qq', label: 'QQ 邮箱', host: 'smtp.qq.com', port: 465, security: 'ssl', hint: '用户名是邮箱地址，密码是在 QQ 邮箱设置里生成的授权码。' },
  { key: 'exmail', label: '腾讯企业邮', host: 'smtp.exmail.qq.com', port: 465, security: 'ssl', hint: '开启安全登录后，密码要用客户端专用密码。' },
  { key: '163', label: '网易 163', host: 'smtp.163.com', port: 465, security: 'ssl', hint: '在 163 邮箱设置里开启 SMTP 服务并生成授权码。' },
  { key: 'aliyun', label: '阿里云邮件推送', host: 'smtpdm.aliyun.com', port: 465, security: 'ssl', hint: '用户名是控制台里的发信地址，密码是为它设置的 SMTP 密码。' },
  { key: 'gmail', label: 'Gmail', host: 'smtp.gmail.com', port: 587, security: 'starttls', hint: '需要开启两步验证，并使用应用专用密码。' },
  { key: 'outlook', label: 'Outlook / Microsoft 365', host: 'smtp.office365.com', port: 587, security: 'starttls', hint: '管理员可能需要为这个邮箱开启 SMTP 认证。' },
] as const satisfies readonly { key: string; label: string; host: string; port: number; security: MailSettingsIn['security']; hint: string }[]

export function useMailSettings(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['mail-settings', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/mail', { params: { path: ws(toValue(workspaceId)) } })),
    enabled: computed(() => toValue(enabled)),
  })
}

export function saveMailSettings(workspaceId: string, body: MailSettingsIn) {
  return unwrap(api.PUT('/api/workspaces/{workspace_id}/mail', { params: { path: ws(workspaceId) }, body }))
}

export function sendTestMail(workspaceId: string, settings: MailSettingsIn, to: string) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/mail/test', { params: { path: ws(workspaceId) }, body: { settings, to } }))
}

export function useOutbox(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['mail-outbox', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/mail/outbox', { params: { path: ws(toValue(workspaceId)) } })),
    refetchInterval: 10_000,
  })
}

export function usePreferences(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['notification-preferences', toValue(workspaceId)]),
    queryFn: () =>
      unwrap(api.GET('/api/workspaces/{workspace_id}/notifications/preferences', { params: { path: ws(toValue(workspaceId)) } })),
  })
}

export function savePreferences(workspaceId: string, muted: Category[]) {
  return unwrap(
    api.PUT('/api/workspaces/{workspace_id}/notifications/preferences', { params: { path: ws(workspaceId) }, body: { muted } }),
  )
}
