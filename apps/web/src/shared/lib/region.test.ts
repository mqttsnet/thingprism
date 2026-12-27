import { describe, expect, it } from 'vitest'

import { applyLanguage } from '../i18n/text'
import { cityName, languageText, offsetText, TIME_ZONES, zoneClock, zoneOffset, zoneText } from './region'

const winter = new Date('2026-12-27T10:42:00Z')
const summer = new Date('2026-07-01T10:42:00Z')

describe('time zones', () => {
  it('follows summer time', () => {
    expect(zoneOffset('America/New_York', winter)).toBe(-300)
    expect(zoneOffset('America/New_York', summer)).toBe(-240)
    expect(zoneOffset('Asia/Kolkata', winter)).toBe(330)
    expect(zoneOffset('Nowhere/At_All', winter)).toBeNull()
  })

  it('writes them as people do', () => {
    expect(zoneText('America/Los_Angeles', winter)).toBe('洛杉矶 UTC−8')
    expect(zoneText('Asia/Kolkata', winter)).toBe('加尔各答 UTC+5:30')
    expect(cityName('America/Argentina/Buenos_Aires')).toBe('Buenos Aires')
    expect(offsetText(0)).toBe('UTC+0')
    expect(zoneClock('Asia/Tokyo', winter)).toContain('19:42')
    applyLanguage('en')
    expect(zoneText('America/Los_Angeles', winter)).toBe('Los Angeles UTC−8')
  })

  it('has a Chinese name for every zone it offers', () => {
    for (const zone of TIME_ZONES) expect(cityName(zone), zone).toMatch(/[一-龥]/)
  })
})

describe('languages', () => {
  it('are named in the interface language', () => {
    expect(languageText('en-US')).toBe('英语（美国）')
    expect(languageText('not a tag')).toBe('not a tag')
    applyLanguage('en')
    expect(languageText('ja-JP')).toBe('Japanese (Japan)')
  })
})
