import type { Role } from '@/app/navigation'

import type { ManagedAnnouncement } from './api'

/** The parts of vue-i18n these helpers use (`useI18n()` or `i18n.global`). */
export interface Translator {
  t: (key: string, values?: Record<string, unknown>) => string
  te: (key: string) => boolean
}

/**
 * A notification category's name and description in the interface language. The server's (Chinese)
 * texts stand in for a category this version of the interface does not know yet.
 */
export function categoryText(
  { t, te }: Translator,
  category: { key: string; label: string; description?: string },
): { label: string; description: string } {
  const key = `notifications.categories.${category.key}`
  if (!te(`${key}.label`)) return { label: category.label, description: category.description ?? '' }
  return { label: t(`${key}.label`), description: t(`${key}.description`) }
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
  if (item.min_role) return t('notifications.manager.audience.role', { role: t(`notifications.roles.${item.min_role as Role}`) })
  return t('notifications.manager.audience.all')
}
