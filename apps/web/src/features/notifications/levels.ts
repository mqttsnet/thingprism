import type { Tone } from '@/shared/ui/StatusDot.vue'

import type { Category, NotificationLevel } from './api'

/** What the ids of cards about a notification begin with. */
export const CARD = 'notification:'

/** What a notification is about, as an icon. */
export const CATEGORY_ICONS: Record<Category, string> = {
  waiting: 'run',
  finished: 'check',
  quota_low: 'chart',
  quota_back: 'clock',
  account_switched: 'swap',
  all_used_up: 'clock',
  sign_in_needed: 'key',
  proxy_problem: 'globe',
  computer_lost: 'pc',
  temporary_window: 'folder',
  member_limit: 'chart',
  accounts_exported: 'key',
  member_joined: 'users',
  membership: 'team',
  your_sign_in: 'key',
  announcement: 'file',
  system_update: 'up2',
}

export const LEVEL_TONES: Record<NotificationLevel, Tone> = { info: 'off', success: 'ok', warning: 'warn', error: 'error' }
