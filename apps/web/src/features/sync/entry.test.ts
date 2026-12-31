import { describe, expect, it } from 'vitest'

import { isSyncLink, pageOf } from './entry'

describe('what somebody puts into the one field', () => {
  it('is a link of sync, in either form', () => {
    expect(isSyncLink(' https://tp.example.com/connect#sync/K7QF-2M9P-X4TD-9HWC ')).toBe(true)
    expect(isSyncLink('thingprism://join?server=https%3A%2F%2Ftp.example.com&code=K7QF2M9PX4TD9HWC&for=sync')).toBe(true)
  })

  it('or a link for connecting a computer, which is something else', () => {
    expect(isSyncLink('https://tp.example.com/connect#K7QF-2M9P-X4TD-9HWC')).toBe(false)
    expect(isSyncLink('thingprism://join?server=https%3A%2F%2Ftp.example.com&code=K7QF2M9PX4TD9HWC')).toBe(false)
  })

  it.each([
    ['sync.example.com', 'https://sync.example.com/settings/sync'],
    ['https://sync.example.com/', 'https://sync.example.com/settings/sync'],
    ['https://example.com/prism', 'https://example.com/prism/settings/sync'],
    ['192.168.1.9:8080', 'http://192.168.1.9:8080/settings/sync'],
    ['nas.local:8080', 'http://nas.local:8080/settings/sync'],
    ['http://localhost:8080/settings/sync', 'http://localhost:8080/settings/sync'],
  ])('or the address of a server: %s', (typed, page) => {
    expect(pageOf(typed)).toBe(page)
  })

  it.each(['', 'hello', 'two words.com', 'javascript:alert(1)'])('or nothing we can use: %s', (typed) => {
    expect(pageOf(typed)).toBeNull()
  })
})
