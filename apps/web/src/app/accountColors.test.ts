import { describe, expect, it } from 'vitest'

import { ACCOUNT_COLORS, accountHex, hueOf, oklchHex, SLOTS } from './accountColors'

describe('the colour of an account', () => {
  it('is one of eight, all different, in both themes', () => {
    for (const dark of [false, true]) expect(new Set(SLOTS.map((slot) => accountHex(slot, dark))).size).toBe(8)
    expect(accountHex('2', false)).toBe(ACCOUNT_COLORS.light[1])
    expect(accountHex('2', true)).toBe(ACCOUNT_COLORS.dark[1])
  })

  it('or a hue, as light as the theme needs', () => {
    expect(accountHex('h120', false)).toBe(oklchHex(0.61, 0.17, 120))
    expect(accountHex('h120', true)).not.toBe(accountHex('h120', false))
    expect(accountHex('h0', false)).toMatch(/^#[0-9A-F]{6}$/)
  })

  it('falls back for a value it does not know', () => {
    for (const odd of [null, undefined, '', '9', 'red']) expect(accountHex(odd, false)).toBe(ACCOUNT_COLORS.light[0])
    expect(hueOf('h300')).toBe(300)
    expect(hueOf('3')).toBe(145)
  })

  it('counts lightness, chroma and hue as CSS does', () => {
    expect(oklchHex(1, 0, 0)).toBe('#FFFFFF')
    expect(oklchHex(0, 0, 0)).toBe('#000000')
    // oklch(0.628 0.2577 29.23) is pure red.
    expect(oklchHex(0.62796, 0.25768, 29.234)).toBe('#FF0000')
  })
})
