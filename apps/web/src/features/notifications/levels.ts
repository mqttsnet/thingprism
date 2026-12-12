import { IconAlertCircle, IconAlertTriangle, IconCircleCheck, IconInfoCircle } from '@tabler/icons-vue'
import type { Component } from 'vue'

import type { NotificationLevel } from './api'

/** Icon and theme colour of each level, for lists, toasts and banners. */
export const LEVEL_ICON: Record<NotificationLevel, Component> = {
  info: IconInfoCircle,
  success: IconCircleCheck,
  warning: IconAlertTriangle,
  error: IconAlertCircle,
}

export function levelColor(level: NotificationLevel): string {
  return `var(--tp-${level})`
}

export function levelSoft(level: NotificationLevel): string {
  return `var(--tp-${level}-soft)`
}
