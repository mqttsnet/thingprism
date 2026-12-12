import { createI18n } from 'vue-i18n'

import { DEFAULT_LOCALE, detectLocale, LOCALES, type Locale, type MessageTree, type Messages } from '@/shared/i18n'

/**
 * The interface texts: every `messages.ts` of the app and of each feature, merged per language (each
 * file keeps its own top-level keys). See shared/i18n for how languages are chosen and added.
 */
export const messageModules = import.meta.glob<{ default: Messages }>(['./**/messages.ts', '../features/*/messages.ts'], {
  eager: true,
})

export function mergeMessages(modules: Record<string, { default: Messages }>): Record<Locale, MessageTree> {
  const merged = Object.fromEntries(LOCALES.map((locale) => [locale, {}])) as Record<Locale, MessageTree>
  for (const [path, module] of Object.entries(modules)) {
    for (const locale of LOCALES) {
      for (const [key, value] of Object.entries(module.default[locale])) {
        if (key in merged[locale]) throw new Error(`${path}: the message key "${key}" is already used by another file`)
        merged[locale][key] = value
      }
    }
  }
  return merged
}

export const i18n = createI18n({
  legacy: false,
  locale: detectLocale(),
  fallbackLocale: DEFAULT_LOCALE,
  messages: mergeMessages(messageModules),
  missingWarn: import.meta.env.DEV,
  fallbackWarn: false,
})
