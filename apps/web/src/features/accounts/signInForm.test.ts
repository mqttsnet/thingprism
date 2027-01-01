import { describe, expect, it } from 'vitest'

import {
  addressOf,
  emptyForm,
  enumOptionsOf,
  firstUses,
  methodOf,
  missing,
  normalizeCallbackPaste,
  otherMethods,
  remainingClock,
  resolvedOptions,
  signInBody,
  signInOrder,
  toggleUse,
  unsavedKey,
  whereOf,
} from './signInForm'
import type { Provider } from './vendors'

const provider = (fields: Partial<Provider>): Provider =>
  ({ id: 'tool', kind: 'tool', use: 'work', login_methods: ['browser', 'api_key'], open_modes: ['cli'], unproven: {}, needs_base_url: false, ...fields }) as Provider

const tool = provider({})
const site = provider({ id: 'site', kind: 'web', use: 'chat', login_methods: ['window'], open_modes: [] })
const unproven = provider({ open_modes: ['desktop'], unproven: { desktop: { code: 'x', text: 'x', params: {} } } })

describe('what a new account is for', () => {
  it('is work where that is sure, else chat', () => {
    expect(firstUses({ work: tool, chat: site })).toEqual({ work: true, chat: false })
    expect(firstUses({ work: unproven, chat: site })).toEqual({ work: false, chat: true })
    expect(firstUses({ work: unproven })).toEqual({ work: true, chat: false })
    expect(firstUses({ chat: site })).toEqual({ work: false, chat: true })
  })

  it('is what the page they come from is about', () => {
    expect(firstUses({ work: tool, chat: site }, 'chat')).toEqual({ work: false, chat: true })
    expect(firstUses({ work: unproven, chat: site }, 'work')).toEqual({ work: true, chat: false })
    expect(firstUses({ work: tool }, 'chat')).toEqual({ work: true, chat: false })
  })

  it('is always something', () => {
    expect(toggleUse({ work: true, chat: false }, 'work')).toBeNull()
    expect(toggleUse({ work: true, chat: false }, 'chat')).toEqual({ work: true, chat: true })
  })

  it('takes one sign-in for each use, work first', () => {
    expect(signInOrder({ work: true, chat: true })).toEqual(['work', 'chat'])
    expect(signInOrder({ work: false, chat: true })).toEqual(['chat'])
  })
})

describe('the request to sign in', () => {
  const form = { ...emptyForm({ work: tool, chat: site }), name: ' 工作 ', color: 'h120', poolId: 'p1', proxyId: 'x1' }

  it('uses the first way to sign in until another is chosen', () => {
    expect(methodOf(form, tool)).toBe('browser')
    expect(methodOf({ ...form, method: 'api_key' }, tool)).toBe('api_key')
    expect(methodOf({ ...form, method: 'device_code' }, tool)).toBe('browser')
  })

  it('puts a login for work into the pool, one for chat into none', () => {
    expect(signInBody(form, tool)).toMatchObject({ provider: 'tool', name: '工作', color: 'h120', pool_id: 'p1', proxy_id: 'x1' })
    expect(signInBody(form, site)).toMatchObject({ provider: 'site', method: 'window', pool_id: null })
  })

  it('adds a login to an account without touching what the account has', () => {
    const body = signInBody(form, site, { id: 'a1' })
    expect(body).toMatchObject({ account_id: 'a1', name: '' })
    expect(body).not.toHaveProperty('proxy_id')
    expect(body).not.toHaveProperty('color')
  })

  it('happens in a window of its own until something else is chosen', () => {
    expect(whereOf(form, tool)).toBe('builtin')
    expect(signInBody(form, tool)).toMatchObject({ method: 'browser', place: 'builtin', browser: null })
    const own = { ...form, place: 'system_browser' as const, browser: 'safari' as const }
    expect(signInBody(own, tool)).toMatchObject({ place: 'system_browser', browser: 'safari' })
    expect(signInBody({ ...own, method: 'api_key', apiKey: 'x' }, tool)).toMatchObject({ place: null, browser: null })
    expect(whereOf({ ...form, method: 'link' }, provider({ login_methods: ['browser', 'link'] }))).toBe('link')
    expect(whereOf({ ...form, method: 'api_key' }, tool)).toBeNull()
  })

  it('keeps the ways without a card apart, and offers no key for a seat', () => {
    const all = provider({ login_methods: ['browser', 'link', 'device_code', 'api_key'] })
    expect(otherMethods(all)).toEqual(['device_code', 'api_key'])
    expect(otherMethods(all, { seat: true })).toEqual(['device_code'])
    const existing = provider({ login_methods: ['browser', 'existing'] })
    expect([otherMethods(existing), otherMethods(existing, { own: false })]).toEqual([['existing'], []])
    expect(otherMethods(site)).toEqual(['window'])
  })

  it('says whose seat it is', () => {
    expect(signInBody(form, tool, null, 's1').seat_id).toBe('s1')
    expect(signInBody(form, tool).seat_id).toBeNull()
  })

  it('sends a key only where one is asked for, and says what is missing', () => {
    const keyed = { ...form, method: 'api_key' as const, apiKey: ' sk-1 ' }
    expect(signInBody(keyed, tool).api_key).toBe('sk-1')
    expect(signInBody({ ...keyed, method: '' }, tool).api_key).toBeNull()
    expect(missing({ ...form, method: 'api_key' }, tool)).toBe('key')
    expect(missing(form, provider({ needs_base_url: true }))).toBe('address')
    expect(missing(form, tool)).toBeNull()
    expect(missing({ ...emptyForm(), baseUrl: 'http://127.0.0.1:11434/v1' }, provider({ needs_base_url: true, login_methods: ['api_key'] })), 'a service of one\'s own may want none').toBeNull()
  })

  it('has an address of its own only where that is another one than the official one', () => {
    const official = { needs_base_url: false, default_base_url: 'https://api.openai.com/v1' }
    expect(addressOf('https://api.openai.com/v1', official)).toBeNull()
    expect(addressOf(' https://api.openai.com/v1/ ', official)).toBeNull()
    expect(addressOf('', official)).toBeNull()
    expect(addressOf('https://relay.test/v1', official)).toBe('https://relay.test/v1')
    const local = { needs_base_url: true, default_base_url: 'http://127.0.0.1:11434/v1' }
    expect(addressOf('http://127.0.0.1:11434/v1', local), 'it is not settled without one').toBe('http://127.0.0.1:11434/v1')
  })

  it('asks a key just what adding it would send', () => {
    const openai = provider({ id: 'openai', kind: 'api', use: 'gateway', login_methods: ['api_key'], default_base_url: 'https://api.openai.com/v1' })
    const filled = { ...emptyForm(), apiKey: ' sk-1 ', baseUrl: 'https://relay.test/v1', proxyId: 'x1' }
    const asked = unsavedKey(filled, openai)
    expect(asked).toEqual({ provider: 'openai', api_key: 'sk-1', base_url: 'https://relay.test/v1', options: {}, proxy_id: 'x1' })
    expect(signInBody(filled, openai)).toMatchObject(asked)
  })

  it('leaves the way out to the workspace until it is settled', () => {
    expect(signInBody(emptyForm(), tool)).not.toHaveProperty('proxy_id')
    expect(unsavedKey(emptyForm(), tool), 'null would send the key out directly').not.toHaveProperty('proxy_id')
    expect(signInBody({ ...emptyForm(), proxyId: '' }, tool).proxy_id).toBeNull()
  })

  it('extracts protocol options from options_schema and includes them in signInBody', () => {
    const relay = provider({
      id: 'relay',
      kind: 'api',
      use: 'gateway',
      login_methods: ['api_key'],
      needs_base_url: true,
      options_schema: {
        properties: {
          speaks: { title: '接口协议', enum: ['auto', 'chat', 'responses', 'messages'], default: 'auto' },
        },
      },
    })
    expect(enumOptionsOf(relay)).toEqual([
      { key: 'speaks', title: '接口协议', values: ['auto', 'chat', 'responses', 'messages'], defaultValue: 'auto' },
    ])
    expect(resolvedOptions(emptyForm(), relay)).toEqual({ speaks: 'auto' })
    const customForm = { ...emptyForm(), apiKey: 'sk-1', baseUrl: ' https://thingroute.com ', options: { speaks: 'messages' } }
    expect(signInBody(customForm, relay)).toMatchObject({
      base_url: 'https://thingroute.com',
      options: { speaks: 'messages' },
    })
  })

  it('normalises pasted callback URLs and formats remaining sign-in validity', () => {
    expect(normalizeCallbackPaste('  "http://localhost:1455/callback?code=abc"  ')).toBe('http://localhost:1455/callback?code=abc')
    expect(normalizeCallbackPaste('redirected to https://example.com/cb?code=123&state=ok now')).toBe('https://example.com/cb?code=123&state=ok')
    expect(normalizeCallbackPaste('  raw-code#state  ')).toBe('raw-code#state')
    expect(normalizeCallbackPaste('   ')).toBe('')

    const now = new Date('2026-12-30T10:00:00Z')
    expect(remainingClock('2026-12-30T10:09:42Z', now)).toBe('09:42')
    expect(remainingClock('2026-12-30T09:59:00Z', now)).toBe('')
    expect(remainingClock(null, now)).toBe('')
  })
})
