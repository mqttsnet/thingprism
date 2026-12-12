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

/** `label` is for pages not translated yet (the members page); the others read notifications.mail.status. */
export const DELIVERY_STATUS: Record<MailDelivery['status'], { label: string; tone: 'success' | 'default' | 'warning' | 'error' | 'info' }> = {
  queued: { label: '等待发送', tone: 'info' },
  sending: { label: '发送中', tone: 'info' },
  sent: { label: '已发送', tone: 'success' },
  failed: { label: '发送失败', tone: 'error' },
}

/** Common mailbox providers: choosing one fills in the server, port and encryption (names in notifications.mail.presets). */
export const MAIL_PRESETS = [
  { key: 'qq', host: 'smtp.qq.com', port: 465, security: 'ssl' },
  { key: 'exmail', host: 'smtp.exmail.qq.com', port: 465, security: 'ssl' },
  { key: 'netease', host: 'smtp.163.com', port: 465, security: 'ssl' },
  { key: 'aliyun', host: 'smtpdm.aliyun.com', port: 465, security: 'ssl' },
  { key: 'gmail', host: 'smtp.gmail.com', port: 587, security: 'starttls' },
  { key: 'outlook', host: 'smtp.office365.com', port: 587, security: 'starttls' },
] as const satisfies readonly { key: string; host: string; port: number; security: MailSettingsIn['security'] }[]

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

/** Levels from least to most pressing; each is also the Naive UI type it is shown with. */
export const LEVELS: readonly NotificationLevel[] = ['info', 'success', 'warning', 'error']

export const DISPLAYS: readonly Announcement['display'][] = ['panel', 'banner', 'popup']

export const ANNOUNCEMENT_TONE: Record<ManagedAnnouncement['status'], 'info' | 'success' | 'default'> = {
  scheduled: 'info',
  active: 'success',
  ended: 'default',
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
