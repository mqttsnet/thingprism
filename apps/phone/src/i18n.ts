import { createI18n } from 'vue-i18n'

import notificationTexts from '@/features/notifications/messages'
import { DEFAULT_LOCALE, detectLocale, LOCALES, STORAGE_KEY, type Locale, type MessageTree } from '@/shared/i18n'

import phoneTexts from './messages'

/** The phone app's texts with the web app's notification texts (category names), per language. */
export const messages = Object.fromEntries(
  LOCALES.map((locale) => [locale, { ...(notificationTexts[locale] as MessageTree), ...(phoneTexts[locale] as MessageTree) }]),
) as Record<Locale, MessageTree>

/** The phone app's texts, in the language the web app uses on this device. */
export const i18n = createI18n({
  legacy: false,
  locale: detectLocale(),
  fallbackLocale: DEFAULT_LOCALE,
  messages,
  missingWarn: import.meta.env.DEV,
  fallbackWarn: false,
})

export function setLocale(locale: Locale): void {
  i18n.global.locale.value = locale
  try {
    globalThis.localStorage?.setItem(STORAGE_KEY, locale)
  } catch {
    // Not remembered: the next visit follows the system language again.
  }
  document.documentElement.lang = locale
}
