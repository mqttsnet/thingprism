import { describe, expect, it } from 'vitest'

import { countdown, pairingLink, secondsLeft } from './pairing'

describe('pairing link', () => {
  it('carries the server address and the code', () => {
    const link = pairingLink('http://192.168.1.20:8736/', 'abc-DEF_1')
    expect(link).toBe('thingprism://pair?server=http%3A%2F%2F192.168.1.20%3A8736&code=abc-DEF_1')
    const parsed = new URL(link)
    expect(parsed.protocol).toBe('thingprism:')
    expect(parsed.searchParams.get('server')).toBe('http://192.168.1.20:8736')
    expect(parsed.searchParams.get('code')).toBe('abc-DEF_1')
  })

  it('counts down to the expiry', () => {
    const now = Date.parse('2026-12-16T10:00:00Z')
    expect(secondsLeft('2026-12-16T10:10:00Z', now)).toBe(600)
    expect(secondsLeft('2026-12-16T09:59:00Z', now)).toBe(0)
    expect(countdown(545)).toBe('9:05')
    expect(countdown(0)).toBe('0:00')
  })
})
