import { useI18n } from 'vue-i18n'

import { formatDateTimeIn, formatTimeIn } from '@/shared/lib/format'

/** Times in the interface language: `ago` (「5 分钟前」, then the date) and `at` (date and time). */
export function useTime() {
  const { locale } = useI18n()
  return {
    ago: (value: string | Date) => formatTimeIn(locale.value, value),
    at: (value: string | Date) => formatDateTimeIn(locale.value, value),
  }
}
