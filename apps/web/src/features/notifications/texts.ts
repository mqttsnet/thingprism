import type { Role } from '@/app/navigation'

import { reasonText } from '@/shared/i18n/reasons'

import type { ManagedAnnouncement, NotificationItem } from './api'

/** The part of vue-i18n this needs (`useI18n()` or `i18n.global`). */
export interface Translator {
  t: (key: string, values?: Record<string, unknown>) => string
}

const SHOWN_NAMES = 3

/**
 * Who an announcement is for: every user (system announcements), every member, a role and above,
 * or chosen members, named from `names` (user id → display name) as far as it knows them.
 */
export function audienceText({ t }: Translator, item: ManagedAnnouncement, names: Readonly<Record<string, string>>): string {
  if (item.scope === 'system') return t('notifications.manager.audience.everyone')
  if (item.user_ids) {
    const known = item.user_ids.flatMap((id) => (names[id] ? [names[id]] : []))
    const shown = known.slice(0, SHOWN_NAMES).join(t('notifications.manager.audience.separator'))
    const count = item.user_ids.length
    if (!shown) return t('notifications.manager.audience.membersCount', { count })
    if (count > Math.min(known.length, SHOWN_NAMES)) return t('notifications.manager.audience.membersMore', { names: shown, count })
    return t('notifications.manager.audience.members', { names: shown })
  }
  if (item.min_role) return t('notifications.manager.audience.role', { role: t(`roles.${item.min_role as Role}`) })
  return t('notifications.manager.audience.all')
}

/** What happened, in the reader's language. One without a code (from an older version) stays as written. */
export const titleOf = (item: Pick<NotificationItem, 'title' | 'title_reason'>) => (item.title_reason ? reasonText(item.title_reason) : item.title)
export const detailOf = (item: Pick<NotificationItem, 'detail' | 'detail_reason'>) => (item.detail_reason ? reasonText(item.detail_reason) : item.detail)
