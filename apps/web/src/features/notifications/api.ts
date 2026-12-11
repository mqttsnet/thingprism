import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'
import type { Router } from 'vue-router'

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

// ---------------------------------------------------------------- inbox and announcements

export type NotificationItem = Schemas['NotificationOut']
export type NotificationLevel = NotificationItem['level']
export type Announcement = Schemas['AnnouncementOut']
export type ManagedAnnouncement = Schemas['AnnouncementAdminOut']
export type AnnouncementIn = Schemas['AnnouncementIn']
export type Pulse = Schemas['Pulse']
export type AnnouncementScope = 'workspace' | 'system'

export const LEVELS: Record<NotificationLevel, { label: string; tone: 'info' | 'success' | 'warning' | 'error' }> = {
  info: { label: '通知', tone: 'info' },
  success: { label: '好消息', tone: 'success' },
  warning: { label: '提醒', tone: 'warning' },
  error: { label: '紧急', tone: 'error' },
}

export const DISPLAYS: Record<Announcement['display'], { label: string; hint: string }> = {
  panel: { label: '工作台公告栏', hint: '出现在工作台的「公告与提醒」和通知中心里' },
  banner: { label: '页面顶部横幅', hint: '另外在每个页面顶部显示，关掉即已读' },
  popup: { label: '打开时弹窗', hint: '另外在打开 ThingPrism 时弹出，点「知道了」才算已读' },
}

export const ANNOUNCEMENT_STATUS: Record<ManagedAnnouncement['status'], { label: string; tone: 'info' | 'success' | 'default' }> = {
  scheduled: { label: '待发布', tone: 'info' },
  active: { label: '展示中', tone: 'success' },
  ended: { label: '已结束', tone: 'default' },
}

export function fetchNotifications(
  workspaceId: string,
  query: { unread_only?: boolean; category?: Category | null; before?: string | null; limit?: number } = {},
) {
  return unwrap(
    api.GET('/api/workspaces/{workspace_id}/notifications', {
      params: { path: ws(workspaceId), query: { ...query, category: query.category ?? undefined, before: query.before ?? undefined } },
    }),
  )
}

export function fetchPulse(workspaceId: string, after: string | null) {
  return unwrap(
    api.GET('/api/workspaces/{workspace_id}/notifications/pulse', {
      params: { path: ws(workspaceId), query: { after: after ?? undefined } },
    }),
  )
}

export function markNotificationsRead(workspaceId: string, body: { ids?: string[]; all: boolean }) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/notifications/read', { params: { path: ws(workspaceId) }, body }))
}

export function deleteNotification(workspaceId: string, notificationId: string) {
  return unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/notifications/{notification_id}', {
      params: { path: { ...ws(workspaceId), notification_id: notificationId } },
    }),
  )
}

export function markAnnouncementRead(workspaceId: string, announcementId: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/announcements/{announcement_id}/read', {
      params: { path: { ...ws(workspaceId), announcement_id: announcementId } },
    }),
  )
}

export function savePushPreferences(workspaceId: string, mutedPush: Category[]) {
  return unwrap(
    api.PUT('/api/workspaces/{workspace_id}/notifications/preferences', {
      params: { path: ws(workspaceId) },
      body: { muted_push: mutedPush },
    }),
  )
}

/** Announcements an admin manages: the workspace's, or (super admins) the server's. */
export function useManagedAnnouncements(scope: AnnouncementScope, workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['managed-announcements', scope, scope === 'workspace' ? toValue(workspaceId) : null]),
    queryFn: () =>
      scope === 'workspace'
        ? unwrap(
            api.GET('/api/workspaces/{workspace_id}/announcements/manage', { params: { path: ws(toValue(workspaceId)) } }),
          )
        : unwrap(api.GET('/api/admin/announcements')),
  })
}

export function saveAnnouncement(scope: AnnouncementScope, workspaceId: string, body: AnnouncementIn, id?: string) {
  if (scope === 'system') {
    return id
      ? unwrap(api.PUT('/api/admin/announcements/{announcement_id}', { params: { path: { announcement_id: id } }, body }))
      : unwrap(api.POST('/api/admin/announcements', { body }))
  }
  return id
    ? unwrap(
        api.PUT('/api/workspaces/{workspace_id}/announcements/manage/{announcement_id}', {
          params: { path: { ...ws(workspaceId), announcement_id: id } },
          body,
        }),
      )
    : unwrap(api.POST('/api/workspaces/{workspace_id}/announcements/manage', { params: { path: ws(workspaceId) }, body }))
}

export function deleteAnnouncement(scope: AnnouncementScope, workspaceId: string, id: string) {
  return scope === 'system'
    ? unwrap(api.DELETE('/api/admin/announcements/{announcement_id}', { params: { path: { announcement_id: id } } }))
    : unwrap(
        api.DELETE('/api/workspaces/{workspace_id}/announcements/manage/{announcement_id}', {
          params: { path: { ...ws(workspaceId), announcement_id: id } },
        }),
      )
}

/**
 * Follow a notification's or announcement's link. `/w/-/…` means that page in the open workspace
 * (notices about the whole server use it); `http(s)` links open in a new tab.
 */
export function openLink(router: Router, link: string, workspaceId: string): void {
  if (!link) return
  if (/^https?:\/\//.test(link)) {
    globalThis.open(link, '_blank', 'noopener')
    return
  }
  void router.push(link.startsWith('/w/-/') ? `/w/${workspaceId}/${link.slice(5)}` : link)
}
