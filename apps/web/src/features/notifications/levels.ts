import type { Tone } from '@/shared/ui/StatusDot.vue'

import type { Category, NotificationLevel } from './api'

/** What a notification is about, as an icon. */
export const CATEGORY_ICONS: Record<Category, string> = {
  quota_low: 'chart',
  account_switched: 'swap',
  all_used_up: 'clock',
  sign_in_needed: 'key',
  proxy_problem: 'globe',
  temporary_window: 'folder',
  member_joined: 'users',
  membership: 'team',
  announcement: 'file',
  system_update: 'up2',
}

export const LEVEL_TONES: Record<NotificationLevel, Tone> = { info: 'off', success: 'ok', warning: 'warn', error: 'error' }
