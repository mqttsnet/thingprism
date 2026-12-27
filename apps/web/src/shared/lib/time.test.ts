import { describe, expect, it } from 'vitest'

import { applyLanguage } from '../i18n/text'
import { calendarDays, daysLeft, durationText, elapsedText, expiryText, sinceText, stampText, untilText } from './time'

// A Sunday evening, in the zone the tests run in.
const now = new Date(2026, 11, 27, 18, 42)
const at = (day: number, hour: number, minute = 0) => new Date(2026, 11, day, hour, minute)

describe('in Chinese', () => {
  it('counts what is near and names the day of what is not', () => {
    expect(untilText(at(27, 19, 22), now)).toBe('40 分钟后')
    expect(untilText(at(27, 20, 42), now)).toBe('2 小时后')
    expect(untilText(at(28, 9), now)).toBe('明天')
    expect(untilText(at(31, 9), now)).toBe('周四')
    expect(untilText(new Date(2027, 0, 27), now)).toBe('1月27日')
    expect(untilText(at(27, 18, 40), now)).toBe('马上')
  })

  it('goes back from minutes to days', () => {
    expect(sinceText(now, now)).toBe('刚刚')
    expect(sinceText(at(27, 18, 34), now)).toBe('8 分钟前')
    expect(sinceText(at(27, 14, 20), now)).toBe('今天 14:20')
    expect(sinceText(at(26, 9, 12), now)).toBe('昨天 09:12')
    expect(sinceText(at(21, 9), now)).toBe('12月21日')
    expect(sinceText(null, now)).toBe('还没用过')
    expect(stampText(at(27, 9, 5), now)).toBe('09:05')
    expect(stampText(at(26, 9, 5), now)).toBe('昨天')
  })

  it('says how long as a person would', () => {
    expect(durationText(at(27, 18, 0), now)).toBe('42 分钟')
    expect(durationText(at(27, 17, 22), now)).toBe('1 小时 20 分')
    expect(durationText(at(27, 16, 42), now)).toBe('2 小时')
    expect(durationText(at(24, 16, 42), now)).toBe('3 天')
    expect(elapsedText(86)).toBe('86 ms')
    expect(elapsedText(4200)).toBe('4.2 秒')
    expect(elapsedText(null)).toBe('')
  })
})

describe('in English', () => {
  it('uses its own words and plurals', () => {
    applyLanguage('en')
    expect(untilText(at(27, 19, 22), now)).toBe('in 40 min')
    expect(untilText(at(31, 9), now)).toBe('Thu')
    expect(untilText(new Date(2027, 0, 27), now)).toBe('Jan 27')
    expect(sinceText(at(26, 9, 12), now)).toBe('yesterday 09:12')
    expect(expiryText(1)).toBe('expires in 1 day')
    expect(expiryText(3)).toBe('expires in 3 days')
  })
})

describe('expiry', () => {
  it('counts calendar days, not hours', () => {
    expect(calendarDays(at(28, 0, 5), now)).toBe(1)
    expect(daysLeft('2026-12-30', now)).toBe(3)
    expect(daysLeft('2026-12-27', now)).toBe(0)
    expect(daysLeft(null, now)).toBeNull()
    expect(expiryText(3)).toBe('3 天后到期')
    expect(expiryText(0)).toBe('今天到期')
    expect(expiryText(-1)).toBe('已到期')
  })
})
