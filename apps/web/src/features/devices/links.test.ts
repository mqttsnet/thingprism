import { describe, expect, it } from 'vitest'

import { appLink, hostOf, looksLikeLink } from './links'

describe('the link that connects a computer', () => {
  it('has a form for the app', () => {
    expect(appLink('https://tp.example.com', 'sync/K7QF-2M9P-X4TD')).toBe('thingprism://join?server=https%3A%2F%2Ftp.example.com&code=K7QF-2M9P-X4TD&for=sync')
    expect(appLink('https://tp.example.com', 'K7QF-2M9P-X4TD')).toBe('thingprism://join?server=https%3A%2F%2Ftp.example.com&code=K7QF-2M9P-X4TD')
  })

  it('names a server without its protocol', () => {
    expect(hostOf('https://tp.example.com:8443')).toBe('tp.example.com:8443')
  })

  it('is told from other text', () => {
    expect(looksLikeLink(' https://tp.example.com/connect#K7QF-2M9P-X4TD ')).toBe(true)
    expect(looksLikeLink('thingprism://join?server=x&code=y')).toBe(true)
    for (const other of ['', 'K7QF-2M9P-X4TD', 'https://tp.example.com/connect', 'https://tp.example.com']) expect(looksLikeLink(other)).toBe(false)
  })
})
