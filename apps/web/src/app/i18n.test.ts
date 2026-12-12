import { describe, expect, it } from 'vitest'

import { LOCALES, type MessageTree } from '@/shared/i18n'

import { i18n, mergeMessages, messageModules } from './i18n'

function keys(tree: MessageTree, prefix = ''): string[] {
  return Object.entries(tree).flatMap(([key, value]) =>
    typeof value === 'string' ? [`${prefix}${key}`] : keys(value, `${prefix}${key}.`),
  )
}

describe('interface texts', () => {
  const merged = mergeMessages(messageModules)
  const chinese = keys(merged['zh-CN']).sort()

  it('are picked up from every messages.ts', () => {
    expect(Object.keys(messageModules).length).toBeGreaterThanOrEqual(4)
    expect(chinese).toContain('updates.dialog.titleNew')
    expect(chinese).toContain('runners.outdated.tag')
    expect(chinese).toContain('notifications.bell.label')
  })

  it('have every key in every language', () => {
    for (const locale of LOCALES) expect(keys(merged[locale]).sort()).toEqual(chinese)
  })

  it('compile in every language', () => {
    const { t } = i18n.global
    const values = { version: '1.0.0', from: '0.9', to: '1.0', date: 'x', time: 'x', count: 2, place: 'x' }
    for (const locale of LOCALES) {
      for (const key of chinese) {
        const text = t(key, values, { locale })
        expect(text, `${locale} ${key}`).not.toBe(key)
        expect(text.trim(), `${locale} ${key}`).not.toBe('')
      }
    }
  })

  it('refuse a top-level key used by two files', () => {
    const one = { default: { 'zh-CN': { a: '一' }, en: { a: 'one' } } }
    expect(() => mergeMessages({ 'a/messages.ts': one, 'b/messages.ts': one })).toThrow(/already used/)
  })
})
