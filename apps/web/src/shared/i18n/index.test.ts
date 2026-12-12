import { describe, expect, it } from 'vitest'

import { detectLocale, joinSentences, matchLocale, pickLanguage } from '.'

describe('interface language', () => {
  it('takes the first preferred language the interface has', () => {
    expect(matchLocale(['fr-FR', 'en-GB', 'zh-CN'])).toBe('en')
    expect(matchLocale(['zh-TW'])).toBe('zh-CN')
    expect(matchLocale(['ZH-cn'])).toBe('zh-CN')
    expect(matchLocale(['fr', 'de'])).toBeUndefined()
  })

  it('prefers a saved choice, then the browser, then Chinese', () => {
    expect(detectLocale('en', ['zh-CN'])).toBe('en')
    expect(detectLocale(null, ['en-US'])).toBe('en')
    expect(detectLocale('xx', ['ja'])).toBe('zh-CN')
    expect(detectLocale(undefined, [])).toBe('zh-CN')
  })
})

describe('texts by language', () => {
  const notes = { 'zh-CN': '更新内容', en: "What's new" }

  it('picks the same tag, then the same language', () => {
    expect(pickLanguage(notes, 'en')).toBe("What's new")
    expect(pickLanguage(notes, 'en-US')).toBe("What's new")
    expect(pickLanguage(notes, 'zh-TW')).toBe('更新内容')
    expect(pickLanguage({ 'en-GB': 'colour' }, 'en')).toBe('colour')
  })

  it('has nothing for another language', () => {
    expect(pickLanguage(notes, 'ja')).toBeUndefined()
    expect(pickLanguage({}, 'en')).toBeUndefined()
    expect(pickLanguage(undefined, 'en')).toBeUndefined()
  })
})

describe('sentences', () => {
  it('run together in Chinese and take a space in English', () => {
    expect(joinSentences('zh-CN', ['数据会保留。', '迁移前先备份。'])).toBe('数据会保留。迁移前先备份。')
    expect(joinSentences('en', ['Data is kept.', false, 'It is backed up first.'])).toBe('Data is kept. It is backed up first.')
  })
})
