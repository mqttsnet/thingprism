import { describe, expect, it } from 'vitest'

import type { NavPage } from '../navigation'
import { appPlatform, switchServerUrl } from './platform'
import { isTabRoot, morePages, phoneTabs, tabOf } from './tabs'

const page = (key: string): NavPage => ({ key, place: 'main', label: `nav.${key}`, icon: key, order: 0 })
const pages = ['overview', 'accounts', 'pools', 'proxies', 'instances', 'usage', 'settings'].map(page)

describe('phone tabs', () => {
  it('gives the everyday pages a tab, in order, and ends with 更多', () => {
    expect(phoneTabs(pages).map((tab) => tab.key)).toEqual(['overview', 'accounts', 'pools', 'instances', 'more'])
  })

  it('lists the other pages on 更多; settings are listed there page by page', () => {
    expect(morePages(pages).map((p) => p.key)).toEqual(['proxies', 'usage'])
  })

  it('has no tab for a page the reader may not open', () => {
    expect(phoneTabs([page('accounts')]).map((tab) => tab.key)).toEqual(['accounts', 'more'])
  })

  it('puts every page under a tab, with a way back everywhere but at its top', () => {
    expect(tabOf('pools')).toBe('pools')
    expect(tabOf('settings')).toBe('more')
    expect(isTabRoot('accounts')).toBe(true)
    expect(isTabRoot('more')).toBe(true)
    expect(isTabRoot('proxies')).toBe(false)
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
