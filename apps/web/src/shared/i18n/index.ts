/**
 * Interface languages. The interface is translated one area at a time: an area keeps its texts in a
 * `messages.ts` next to its code (`defineMessages`), which app/i18n.ts picks up; text that has not
 * moved there yet is Chinese. To add a language, add it to LOCALES and translate every
 * `messages.ts` (messages.test.ts checks that each language has every key).
 *
 * The language follows the browser (the system language in the desktop app) unless one was chosen
 * and saved under STORAGE_KEY; anything else gets DEFAULT_LOCALE.
 */
export const LOCALES = ['zh-CN', 'en'] as const
export type Locale = (typeof LOCALES)[number]
export const DEFAULT_LOCALE: Locale = 'zh-CN'
export const STORAGE_KEY = 'tp.locale'

/** The first of the reader's preferred languages (BCP 47 tags) the interface has. */
export function matchLocale(preferred: readonly string[]): Locale | undefined {
  for (const tag of preferred) {
    const found = pickTag(LOCALES, tag)
    if (found) return found
  }
  return undefined
}

export function detectLocale(
  stored: string | null | undefined = readStored(),
  preferred: readonly string[] = browserLanguages(),
): Locale {
  return (stored && matchLocale([stored])) || matchLocale(preferred) || DEFAULT_LOCALE
}

/**
 * The text for `locale` among texts by language tag: the same tag, else the same language (`zh-TW`
 * reads `zh-CN` before nothing). Undefined when none is in that language.
 */
export function pickLanguage<T>(byTag: Readonly<Record<string, T>> | undefined, locale: string): T | undefined {
  const tag = byTag ? pickTag(Object.keys(byTag), locale) : undefined
  return tag === undefined ? undefined : byTag?.[tag]
}

/** Sentences as one text: Chinese and Japanese run them together, other languages put a space between. */
export function joinSentences(locale: string, sentences: readonly (string | false | null | undefined)[]): string {
  const separator = /^(zh|ja)\b/i.test(locale) ? '' : ' '
  return sentences.filter(Boolean).join(separator)
}

function pickTag<T extends string>(tags: readonly T[], wanted: string): T | undefined {
  const lower = wanted.toLowerCase()
  const language = lower.split('-')[0]
  return (
    tags.find((tag) => tag.toLowerCase() === lower) ?? tags.find((tag) => tag.toLowerCase().split('-')[0] === language)
  )
}

function readStored(): string | null {
  try {
    return globalThis.localStorage?.getItem(STORAGE_KEY) ?? null
  } catch {
    return null
  }
}

function browserLanguages(): readonly string[] {
  const nav = globalThis.navigator
  if (!nav) return []
  return nav.languages?.length ? nav.languages : [nav.language]
}

/** Message texts: nested keys, strings at the leaves (vue-i18n syntax: `{name}` for a value). */
export interface MessageTree {
  [key: string]: string | MessageTree
}

type SameKeys<T> = { [K in keyof T]: T[K] extends string ? string : SameKeys<T[K]> }

/** Every language has the keys of the Chinese texts, which TypeScript checks. */
export type Messages<T extends MessageTree = MessageTree> = { 'zh-CN': T } & {
  [L in Exclude<Locale, 'zh-CN'>]: SameKeys<T>
}

/** An area's texts in every language, for its `messages.ts` (the default export). */
export function defineMessages<T extends MessageTree>(messages: { 'zh-CN': T } & {
  [L in Exclude<Locale, 'zh-CN'>]: NoInfer<SameKeys<T>>
}): Messages<T> {
  return messages
}
