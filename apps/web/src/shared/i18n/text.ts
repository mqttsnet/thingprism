import { computed, type ComputedRef } from 'vue'
import { createI18n } from 'vue-i18n'

import { DEFAULT_LOCALE, detectLocale, STORAGE_KEY, type Locale, type MessageTree } from './index'

/**
 * The one way to put words on the screen: `t('common.save')` in a template, a computed or plain
 * code. It is reactive, so a change of language shows at once. app/i18n.ts registers the texts.
 *
 * Values go in as parameters, never by joining pieces; `count` also picks the plural form
 * (「{count} account | {count} accounts」).
 */
export const i18n = createI18n({
  legacy: false,
  locale: detectLocale(),
  fallbackLocale: DEFAULT_LOCALE,
  messages: {} as Record<string, MessageTree>,
  missingWarn: import.meta.env.DEV,
  fallbackWarn: false,
})

export type TextParams = Record<string, string | number>

export function t(key: string, params: TextParams = {}): string {
  const { count } = params
  return typeof count === 'number' ? i18n.global.t(key, params, count) : i18n.global.t(key, params)
}

/** Whether there is a text for `key` in the language shown, or in the fallback. */
export function hasText(key: string): boolean {
  return i18n.global.te(key) || i18n.global.te(key, DEFAULT_LOCALE)
}

export const locale: ComputedRef<Locale> = computed(() => i18n.global.locale.value as Locale)

/** Names in a row, as the language writes them: 「甲、乙」, "A, B". */
export function listText(items: readonly string[]): string {
  return items.join(locale.value === 'en' ? ', ' : '、')
}

// ---------------------------------------------------------------- choosing a language

export type Language = 'auto' | Locale

export function readLanguage(): Language {
  try {
    const saved = globalThis.localStorage?.getItem(STORAGE_KEY)
    return saved === 'zh-CN' || saved === 'en' ? saved : 'auto'
  } catch {
    return 'auto'
  }
}

/** Show the interface in `language` from now on; `auto` follows the browser or the system. */
export function applyLanguage(language: Language): void {
  try {
    if (language === 'auto') globalThis.localStorage?.removeItem(STORAGE_KEY)
    else globalThis.localStorage?.setItem(STORAGE_KEY, language)
  } catch {
    // Blocked storage: the choice lasts until the page is closed.
  }
  i18n.global.locale.value = language === 'auto' ? detectLocale(null) : language
  if (globalThis.document) document.documentElement.lang = i18n.global.locale.value
}
