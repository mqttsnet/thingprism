import { describe, expect, it } from 'vitest'

import type { AccountCheck, IncomingAccount } from './api'
import { arrives, firstChoice, noteOf, serverIsHere, stepOf, toBase64, wanted, wordsOf } from './state'

type SignIn = IncomingAccount['logins'][number]['sign_in']
const account = (key: string, signIns: SignIn[] = ['needed'], more: Partial<IncomingAccount> = {}) =>
  ({ key, name: key, here: null, problem: null, logins: signIns.map((sign_in) => ({ sign_in })), ...more }) as unknown as IncomingAccount

describe('how ready an account is', () => {
  it('says the worst of its logins', () => {
    expect(arrives(account('a1', ['carried', 'key']))).toBe('carried')
    expect(arrives(account('a1', ['key']))).toBe('key')
    expect(arrives(account('a1', ['needed', 'needed']))).toBe('needed')
    expect(arrives(account('a1', ['carried', 'needed']))).toBe('some')
    expect(arrives(account('a1', ['used', 'used']))).toBe('used')
    expect(arrives(account('a1', ['key', 'used']))).toBe('some')
  })
})

describe('what is brought', () => {
  const list = [
    account('new'),
    account('here', ['needed'], { here: 'id' }),
    account('unknown', ['needed'], { problem: { code: 'provider_missing', text: '', params: {} } }),
  ]

  it('is everything new, and nothing that is here', () => {
    expect(wanted(list, firstChoice(list))).toEqual([{ key: 'new', if_here: 'skip' }])
  })

  it('follows the choice', () => {
    const choice = { chosen: new Set(['unknown']), ifHere: { here: 'both' as const } }
    expect(wanted(list, choice)).toEqual([{ key: 'here', if_here: 'both' }])
  })
})

describe('the note below the table', () => {
  const check = (more: Partial<AccountCheck>) => ({ country_changed: false, problem: null, rows: [], ...more }) as unknown as AccountCheck
  const hardware = check({ rows: [{ item: 'canvas', before: 'a', here: 'b', verdict: 'different' }] })
  const silent = check({ problem: { code: 'proxy_unreachable', text: '', params: {} } })

  it('names the greatest risk', () => {
    expect(noteOf([hardware, silent, check({ country_changed: true })]).kind).toBe('country')
    expect(noteOf([hardware, silent])).toEqual({ kind: 'proxy', check: silent })
    expect(noteOf([hardware]).kind).toBe('hardware')
    expect(noteOf([check({ rows: [{ item: 'webgl', before: null, here: 'b', verdict: 'unknown' }] })]).kind).toBe('moved')
  })
})

it('knows where a move is', () => {
  const there = { state: 'packed' as const, taken: false }
  expect(stepOf(undefined)).toBe('packing')
  expect(stepOf({ state: 'ready', may_come_back: true, items: [there] })).toBe('ready')
  expect(stepOf({ state: 'away', may_come_back: false, items: [there] })).toBe('away')
  expect(stepOf({ state: 'away', may_come_back: true, items: [there] })).toBe('tooOld')
  // One that stayed says nothing about the others.
  const works = [{ ...there, taken: true }, { state: 'failed' as const, taken: false }]
  expect(stepOf({ state: 'away', may_come_back: false, items: works })).toBe('works')
  expect(stepOf({ state: 'away', may_come_back: true, items: [...works, there] })).toBe('tooOld')
  expect(stepOf({ state: 'back', may_come_back: false, items: [there] })).toBe('returned')
})

it('says that something is done only when the computer has said so', () => {
  expect(wordsOf('returned', true, false)).toBe('returning')
  expect(wordsOf('returned', true, true)).toBe('returnsLater')
  expect(wordsOf('returned', false, true)).toBe('returned')
  expect(wordsOf('arrived', true, false)).toBe('deleting')
  expect(wordsOf('arrived', true, true)).toBe('deletesLater')
  expect(wordsOf('arrived', false, false)).toBe('arrived')
  expect(wordsOf('away', true, true)).toBe('away')
})

it('knows a server on this computer from any other', () => {
  for (const name of ['localhost', 'tp.localhost', '127.0.0.1', '127.0.1.1', '[::1]']) expect(serverIsHere(name)).toBe(true)
  for (const name of ['192.168.1.8', 'nas.local', '127.0.0.1.example.com', 'localhost.example.com', 'thingprism.example.com']) expect(serverIsHere(name)).toBe(false)
})

it('turns a large file into text without running out of arguments', () => {
  const bytes = new Uint8Array(300_000).map((_, i) => i % 256)
  expect(Uint8Array.from(atob(toBase64(bytes)), (c) => c.charCodeAt(0))).toEqual(bytes)
})
