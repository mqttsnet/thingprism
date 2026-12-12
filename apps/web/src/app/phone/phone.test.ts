import { describe, expect, it } from 'vitest'

import { navTree } from '../navigation'
import { router } from '../router'
import { appPlatform, switchServerUrl } from './platform'
import { isTabRoot, moreSections, phoneTabs, tabOf } from './tabs'

const tree = (role: string) => navTree(router.getRoutes(), role)

describe('phone tabs', () => {
  it('gives the everyday areas a tab, in navigation order, and ends with 我的', () => {
    const tabs = phoneTabs(tree('owner'))
    expect(tabs.map((tab) => [tab.key, tab.label, tab.pages.map((page) => page.key)])).toEqual([
      ['home', '工作台', ['home']],
      ['content', '内容', ['works', 'variants', 'assistant']],
      ['library', '素材', ['media', 'sources']],
      ['publish', '分发', ['publish', 'publish-calendar']],
      ['me', '我的', []],
    ])
    expect(moreSections(tree('owner')).map((section) => section.key)).toEqual(['agent', 'accounts', 'insights'])
  })

  it('follows the role: a viewer gets no AI pages and no runners or proxies', () => {
    const tabs = phoneTabs(tree('viewer'))
    expect(tabs.find((tab) => tab.key === 'content')?.pages.map((page) => page.key)).toEqual(['works', 'variants'])
    expect(moreSections(tree('viewer')).map((section) => [section.key, section.pages.map((page) => page.key)])).toEqual([
      ['accounts', ['accounts']],
      ['insights', ['insights']],
    ])
  })

  it('puts every page under a tab, pages without one under 我的', () => {
    const tabs = phoneTabs(tree('owner'))
    expect(tabOf(tabs, 'variants')).toBe('content')
    expect(tabOf(tabs, 'publish-calendar')).toBe('publish')
    expect(tabOf(tabs, 'accounts')).toBe('me')
    expect(tabOf(tabs, 'settings-members')).toBe('me')
  })

  it('shows a back button everywhere but on the top page of a tab', () => {
    const tabs = phoneTabs(tree('owner'))
    expect(isTabRoot(tabs, 'works')).toBe(true)
    expect(isTabRoot(tabs, 'sources')).toBe(true)
    expect(isTabRoot(tabs, 'me')).toBe(true)
    expect(isTabRoot(tabs, 'work')).toBe(false)
    expect(isTabRoot(tabs, 'accounts')).toBe(false)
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
