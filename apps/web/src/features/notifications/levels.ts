import type { Tone } from '@/shared/ui/StatusDot.vue'

import type { NotificationLevel } from './api'

/** What the ids of cards about a notification begin with. */
export const CARD = 'notification:'

export const LEVEL_TONES: Record<NotificationLevel, Tone> = { info: 'off', success: 'ok', warning: 'warn', error: 'error' }
