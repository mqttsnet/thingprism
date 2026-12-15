import { describe, expect, it } from 'vitest'

import { LOCALES, type MessageTree } from '@/shared/i18n'

import { i18n, messages } from './i18n'

function keys(tree: MessageTree, prefix = ''): string[] {
  return Object.entries(tree).flatMap(([key, value]) =>
    typeof value === 'string' ? [`${prefix}${key}`] : keys(value, `${prefix}${key}.`),
  )
}

describe('phone app texts', () => {
  const chinese = keys(messages['zh-CN']).sort()

  it('have every key in every language', () => {
    for (const locale of LOCALES) expect(keys(messages[locale]).sort()).toEqual(chinese)
  })

  it('compile in every language', () => {
    const { t } = i18n.global
    const values = { count: 2, time: 'x', name: 'x', platform: 'x', port: 8736, n: 1, attempt: 1, email: 'x', version: '1', published: 1, accounts: 1 }
    for (const locale of LOCALES) {
      for (const key of chinese) {
        const text = t(key, values, { locale })
        expect(text, `${locale} ${key}`).not.toBe(key)
        expect(text.trim(), `${locale} ${key}`).not.toBe('')
      }
    }
  })

  it('include the notification categories of the web app', () => {
    expect(chinese).toContain('notifications.categories.publish_problem.label')
    expect(chinese).toContain('tabs.home')
  })
})
