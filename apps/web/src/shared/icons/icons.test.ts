import { describe, expect, it } from 'vitest'

import { applyLanguage } from '../i18n/text'
import { countryName, flagUrl } from './flags'
import { BRAND_ICONS, FALLBACK_ICON, iconName, mountSprite, symbolId, toSymbol, UI_ICONS } from './sprite'

const sources = import.meta.glob<string>(['../../**/*.{vue,ts}', '!../../**/*.test.ts', '!../../shared/api/**'], {
  eager: true,
  query: '?raw',
  import: 'default',
})

/** Icon names written in the code: `<Icon name="x">`, `icon="x"`, `icon: 'x'`. */
function named(code: string): string[] {
  const tag = [...code.matchAll(/<Icon\b[^>]*?\sname="([\w-]+)"/g)]
  const attribute = [...code.matchAll(/(?<![:\w-])icon="([\w-]+)"/g)]
  const property = [...code.matchAll(/\bicon: '([\w-]+)'/g)]
  return [...tag, ...attribute, ...property].map((m) => m[1]!)
}

describe('icons', () => {
  it('has a file for every icon the code names', () => {
    const missing = Object.entries(sources).flatMap(([path, code]) =>
      named(code)
        .filter((name) => !BRAND_ICONS.has(name) && !UI_ICONS.has(name))
        .map((name) => `${path}: ${name}`),
    )
    expect(missing).toEqual([])
  })

  it('names no drawing twice', () => {
    expect([...BRAND_ICONS].filter((name) => UI_ICONS.has(name))).toEqual([])
  })

  it('falls back to a key for a vendor without a logo', () => {
    expect(iconName('openai')).toBe('openai')
    expect(iconName('somebody-new')).toBe(FALLBACK_ICON)
    expect(iconName(null)).toBe(FALLBACK_ICON)
  })

  it('keeps gradient ids of two files apart', () => {
    const file = (color: string) =>
      `<svg viewBox="0 0 8 8"><title>x</title><linearGradient id="a"><stop stop-color="${color}"/></linearGradient><path fill="url(#a)"/></svg>`
    const one = toSymbol('one', file('red'))
    expect(one).toContain('viewBox="0 0 8 8"')
    expect(one).not.toContain('<title>')
    expect(one).toContain('url(#tp-icon-one-a)')
    expect(toSymbol('two', file('blue'))).toContain('id="tp-icon-two-a"')
  })

  it('puts the sprite into the page once', () => {
    mountSprite()
    mountSprite()
    expect(document.querySelectorAll('#tp-icons')).toHaveLength(1)
    expect(document.getElementById(symbolId('search'))).not.toBeNull()
  })
})

describe('flags', () => {
  it('finds a flag whatever the case of the code', () => {
    expect(flagUrl('US')).toBeTruthy()
    expect(flagUrl('sg')).toBeTruthy()
    expect(flagUrl('zz')).toBeUndefined()
    expect(flagUrl(null)).toBeUndefined()
  })

  it('names countries in the interface language', () => {
    expect(countryName('US')).toBe('美国')
    expect(countryName('hk')).toBe('中国香港')
    expect(countryName(null)).toBe('未知')
    applyLanguage('en')
    expect(countryName('US')).toBe('United States')
  })
})
