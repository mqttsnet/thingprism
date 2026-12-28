import { describe, expect, it } from 'vitest'

import { LOCALES, type MessageTree } from '@/shared/i18n'
import { hasText } from '@/shared/i18n/text'

import { i18n, mergeMessages, messageModules } from './i18n'

function leaves(tree: MessageTree, prefix = ''): [string, string][] {
  return Object.entries(tree).flatMap(([key, value]): [string, string][] =>
    typeof value === 'string' ? [[`${prefix}${key}`, value]] : leaves(value, `${prefix}${key}.`),
  )
}

const merged = mergeMessages(messageModules)
const texts = Object.fromEntries(LOCALES.map((locale) => [locale, new Map(leaves(merged[locale]))]))
const chinese = texts['zh-CN']!

const sources = import.meta.glob<string>(['../**/*.{vue,ts}', '!../**/*.test.ts', '!../**/*messages.ts', '!../shared/api/generated/**'], {
  eager: true,
  query: '?raw',
  import: 'default',
})

/** Values a text takes: `{name}`. */
const parameters = (text: string) => [...new Set([...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]!))].sort()

describe('interface texts', () => {
  it('have every key in every language, with the same values', () => {
    for (const locale of LOCALES) {
      expect([...texts[locale]!.keys()].sort()).toEqual([...chinese.keys()].sort())
      for (const [key, text] of texts[locale]!) expect([key, parameters(text)]).toEqual([key, parameters(chinese.get(key)!)])
    }
  })

  it('compile in every language', () => {
    for (const locale of LOCALES) {
      for (const [key, text] of texts[locale]!) {
        const values = Object.fromEntries(parameters(text).map((name) => [name, name === 'count' ? 2 : 'x']))
        const shown = i18n.global.t(key, values, { locale, plural: 2 })
        expect(shown.trim(), `${locale} ${key}`).not.toBe('')
        expect(shown, `${locale} ${key}`).not.toMatch(/\{\w+\}/)
      }
    }
  })

  it('exist for every key the code names', () => {
    const missing = Object.entries(sources).flatMap(([path, code]) =>
      [...code.matchAll(/(?<![\w.])\$?t\(\s*'([\w-]+(?:\.[\w-]+)+)'/g)]
        .map((m) => m[1]!)
        .filter((key) => !hasText(key))
        .map((key) => `${path}: ${key}`),
    )
    expect(missing).toEqual([])
  })

  it('stand in messages.ts, where every language has them, and not in the code', () => {
    // A language is called by its own name everywhere, and people type 万 as a unit.
    const meant = ['./auth/AuthLayout.vue', '../features/team/texts.ts']
    const comments = /\/\*[\s\S]*?\*\/|<!--[\s\S]*?-->|(^|\s)\/\/.*/g
    const found = Object.entries(sources)
      .filter(([path]) => !meant.includes(path))
      .flatMap(([path, code]) => [...code.replace(comments, '').matchAll(/.*\p{Script=Han}.*/gu)].map((line) => `${path}: ${line[0].trim()}`))
    expect(found).toEqual([])
  })

  it('refuse a top-level key used by two files', () => {
    const one = { default: { 'zh-CN': { a: '一' }, en: { a: 'one' } } }
    expect(() => mergeMessages({ 'a/messages.ts': one, 'b/messages.ts': one })).toThrow(/already used/)
  })
})
