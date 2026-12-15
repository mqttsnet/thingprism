import { afterEach, describe, expect, it } from 'vitest'

import {
  appPlatform,
  DESKTOP_SITE_KEY,
  goesToPhoneApp,
  phonePath,
  phoneUrl,
  setDesktopSite,
  switchServerUrl,
  wantsDesktopSite,
} from './phoneApp'

const page = (name: string, query: Record<string, string> = {}, open = false) => ({ name, query, meta: { open } })

describe('phones get the phone app', () => {
  afterEach(() => localStorage.removeItem(DESKTOP_SITE_KEY))

  it('maps web pages to the phone app, with the workspace', () => {
    expect(phonePath('/w/ws1')).toBe('/?w=ws1')
    expect(phonePath('/w/ws1/works')).toBe('/works?w=ws1')
    expect(phonePath('/w/ws1/works/abc/edit')).toBe('/works/abc?w=ws1')
    expect(phonePath('/w/ws1/works/abc/variants/doc')).toBe('/works/abc?w=ws1')
    expect(phonePath('/w/ws1/publish?job=j1')).toBe('/jobs/j1?w=ws1')
    expect(phonePath('/w/ws1/publish')).toBe('/jobs?w=ws1')
    expect(phonePath('/w/ws1/accounts?account=a1')).toBe('/accounts/a1?w=ws1')
    expect(phonePath('/w/ws1/agent/t1')).toBe('/agent/t1?w=ws1')
    expect(phonePath('/w/ws1/settings/security')).toBe('/me/security?w=ws1')
    expect(phonePath('/w/-/settings/about')).toBe('/me')
    expect(phonePath('/login?redirect=/w/ws1')).toBe('/login')
  })

  it('keeps computer-only pages out of the phone app', () => {
    for (const path of ['/w/ws1/settings/members', '/w/ws1/runners', '/w/ws1/publish/calendar', '/w/ws1/agent/schedules', '/w/ws1/sources']) {
      expect(phonePath(path)).toBeNull()
    }
    expect(phoneUrl('/w/ws1/runners')).toBe('/m/?w=ws1')
    expect(phoneUrl('/w/ws1/works/abc')).toBe('/m/works/abc?w=ws1')
    expect(phoneUrl('/')).toBe('/m/')
  })

  it('sends phone-sized windows there, except setup, sign-up and invitations', () => {
    expect(goesToPhoneApp(page('home'), true)).toBe(true)
    expect(goesToPhoneApp(page('login'), true)).toBe(true)
    expect(goesToPhoneApp(page('home'), false)).toBe(false)
    expect(goesToPhoneApp(page('setup'), true)).toBe(false)
    expect(goesToPhoneApp(page('register'), true)).toBe(false)
    expect(goesToPhoneApp(page('invite', {}, true), true)).toBe(false)
  })

  it('remembers a reader who chose the computer pages', () => {
    expect(goesToPhoneApp(page('home', { desktop: '1' }), true)).toBe(false)
    expect(wantsDesktopSite()).toBe(true)
    expect(goesToPhoneApp(page('works'), true)).toBe(false)
    setDesktopSite(false)
    expect(goesToPhoneApp(page('works'), true)).toBe(true)
  })
})

describe('mobile app', () => {
  const safari =
    'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148'
  const chrome =
    'Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36'

  it('is recognised by the name the app appends to the user agent', () => {
    expect(appPlatform(safari)).toBeNull()
    expect(appPlatform(chrome)).toBeNull()
    expect(appPlatform(`${safari} ThingPrismApp`)).toBe('ios')
    expect(appPlatform(`${chrome} ThingPrismApp`)).toBe('android')
    expect(appPlatform(`${safari} NotThingPrismApps`)).toBeNull()
  })

  it("switches server on the app's own connect page", () => {
    expect(switchServerUrl('ios')).toBe('capacitor://localhost/index.html?switch=1')
    expect(switchServerUrl('android')).toBe('https://localhost/index.html?switch=1')
    expect(switchServerUrl(null)).toBeNull()
  })
})
