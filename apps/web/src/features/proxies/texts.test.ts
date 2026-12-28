import { describe, expect, it } from 'vitest'

import { applyLanguage } from '@/shared/i18n/text'

import { addressText, placeText } from './texts'

describe('where a proxy comes out', () => {
  it('is said in the interface language, as far as it is known', () => {
    const losAngeles = { country: 'US', city: 'Los Angeles', timezone: 'America/Los_Angeles' }
    expect(placeText(losAngeles)).toBe('美国 · 洛杉矶')
    expect(placeText({ country: 'US', city: 'Ashburn', timezone: 'America/New_York' })).toBe('美国 · Ashburn')
    expect(placeText({ country: 'SG', city: 'Singapore', timezone: 'Asia/Singapore' })).toBe('新加坡')
    expect(placeText({ country: 'DE', city: null, timezone: null })).toBe('德国')
    expect(placeText(null)).toBe('')
    applyLanguage('en')
    expect(placeText(losAngeles)).toBe('United States · Los Angeles')
  })

  it('never shows the user name', () => {
    expect(addressText({ kind: 'socks5', host: 'us1.proxy.example', port: 1080 })).toBe('SOCKS5 · us1.proxy.example:1080')
  })
})
