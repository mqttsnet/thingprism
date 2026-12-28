import { describe, expect, it } from 'vitest'

import { computerZone } from '@/shared/lib/region'

import { localeOf, timezoneOf, zoneGap } from './region'

const losAngeles = { timezone: 'America/Los_Angeles', locale: 'en-US' }
const now = new Date('2026-12-27T10:00:00Z')

describe('time zone and language of an account', () => {
  it('follow the proxy, unless somebody chose otherwise', () => {
    expect(timezoneOf({ timezone: null }, losAngeles)).toEqual({ value: 'America/Los_Angeles', how: 'auto' })
    expect(timezoneOf({ timezone: 'device' }, losAngeles)).toEqual({ value: computerZone(), how: 'system' })
    expect(timezoneOf({ timezone: 'Asia/Tokyo' }, losAngeles)).toEqual({ value: 'Asia/Tokyo', how: 'manual' })
    expect(localeOf({ locale: null }, losAngeles).value).toBe('en-US')
  })

  it('follow the computer without a proxy', () => {
    expect(timezoneOf({ timezone: null }, null)).toEqual({ value: computerZone(), how: 'auto' })
  })

  it('say how far a choice is from where the proxy is', () => {
    expect(zoneGap('Asia/Tokyo', losAngeles, now)).toBe(17)
    expect(zoneGap('America/Los_Angeles', losAngeles, now)).toBe(0)
    expect(zoneGap('Asia/Tokyo', null, now)).toBe(0)
  })
})
