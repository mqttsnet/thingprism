import { describe, expect, it } from 'vitest'

import { appLink, hostOf, joinCommand, looksLikeLink } from './links'

describe('the link that connects a computer', () => {
  it('has a form for the app and one for a terminal', () => {
    expect(appLink('https://tp.example.com', 'K7QF-2M9P-X4TD')).toBe('thingprism://join?server=https%3A%2F%2Ftp.example.com&code=K7QF-2M9P-X4TD')
    expect(joinCommand('https://tp.example.com/connect#K7QF')).toBe("thingprism runner --join 'https://tp.example.com/connect#K7QF'")
  })

  it('never ends the quotes of the command', () => {
    expect(joinCommand("https://x/connect#a'; rm -rf ~; '")).toBe("thingprism runner --join 'https://x/connect#a%27; rm -rf ~; %27'")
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
