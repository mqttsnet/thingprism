import { locale, t } from '@/shared/i18n/text'
import { clockText, dayText } from '@/shared/lib/time'

import type { Days, UsagePoint } from './api'

/** What a column of the chart is called: the hour today, the weekday this week, else the day. */
export function pointText(point: Pick<UsagePoint, 'at'>, days: Days): string {
  if (days === 1) return clockText(point.at)
  if (days === 7) return new Intl.DateTimeFormat(locale.value, { weekday: 'short' }).format(new Date(point.at))
  return dayText(point.at)
}

/** A row without a name: work that belongs to no account or project. */
export const rowName = (name: string) => name || t('usage.unassigned')
