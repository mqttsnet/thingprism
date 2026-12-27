import { LOCALES, type Locale, type MessageTree, type Messages } from '@/shared/i18n'
import { i18n } from '@/shared/i18n/text'

/**
 * The interface texts: every `messages.ts` of the app, the shared parts, each feature and each
 * vendor, merged per language. Each file keeps its own top-level keys.
 */
export const messageModules = import.meta.glob<{ default: Messages }>(
  ['./**/messages.ts', '../shared/**/*messages.ts', '../features/*/messages.ts', '../providers/**/messages.ts'],
  { eager: true },
)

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

for (const [locale, messages] of Object.entries(mergeMessages(messageModules))) i18n.global.setLocaleMessage(locale, messages)

export { i18n }
