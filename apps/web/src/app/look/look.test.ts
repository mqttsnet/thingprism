import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { nextTick } from 'vue'

import { ACCENTS, paletteOf, shade, TONES, type Accent, type Tone } from '../theme'
import { useLook } from '.'
import { DEFAULT_LOOK, LOOK_KEY, LOOK_OPTIONS, parseLook, writeLook, type Look } from './options'

/** Contrast of two colours as WCAG counts it. */
function contrast(a: string, b: string): number {
  const light = (color: string) => {
    const [r, g, bl] = [1, 3, 5].map((at) => {
      const c = parseInt(color.slice(at, at + 2), 16) / 255
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * bl!
  }
  const [high, low] = [light(a), light(b)].sort((x, y) => y - x)
  return (high! + 0.05) / (low! + 0.05)
}

describe('saved looks', () => {
  it('come back as they were', () => {
    const look: Look = { ...DEFAULT_LOOK, theme: 'dark', accent: 'violet', size: 110, glass: false }
    expect(parseLook(writeLook(look))).toEqual(look)
  })

  it('fall back to the default value by value', () => {
    expect(parseLook(null)).toEqual(DEFAULT_LOOK)
    expect(parseLook('not json')).toEqual(DEFAULT_LOOK)
    expect(parseLook('{"v":0,"theme":"dark"}')).toEqual(DEFAULT_LOOK)
    expect(parseLook('{"v":1,"theme":"dark","accent":"neon","size":"110"}')).toEqual({ ...DEFAULT_LOOK, theme: 'dark' })
  })
})

describe('accents', () => {
  const accents = Object.keys(ACCENTS) as Accent[]
  const palette = (accent: Accent, dark: boolean) => paletteOf({ dark, accent, tone: 'prism', moreContrast: false })

  it('keep the text on a button readable in light and dark: at least 4.5 to 1', () => {
    for (const accent of accents) {
      for (const dark of [false, true]) {
        const { primary, onPrimary } = palette(accent, dark)
        expect(contrast(primary, onPrimary), `${accent} ${dark ? 'dark' : 'light'}`).toBeGreaterThanOrEqual(4.5)
      }
    }
  })

  it('never touch the colours of states', () => {
    for (const dark of [false, true]) {
      const states = (accent: Accent) => {
        const { success, warning, warningFill, error, info, track } = palette(accent, dark)
        return { success, warning, warningFill, error, info, track }
      }
      for (const accent of accents) expect(states(accent)).toEqual(states('coral'))
    }
  })

  it('shade towards white and black', () => {
    expect(shade('#808080', 1)).toBe('#FFFFFF')
    expect(shade('#808080', -1)).toBe('#000000')
    expect(shade('#112233', 0)).toBe('#112233')
  })
})

describe('the look on the page', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  function applied(): string {
    const root = document.createElement('html')
    useLook().apply(root)
    return JSON.stringify([root.getAttribute('style'), { ...root.dataset }])
  }

  it('shows every value of every option', () => {
    const store = useLook()
    // The bar is drawn or not by its own component; it leaves no trace on the page's root.
    for (const [key, values] of Object.entries(LOOK_OPTIONS).filter(([key]) => key !== 'quotaBar')) {
      const seen = values.map((value) => {
        store.set(key as keyof Look, value as never)
        return applied()
      })
      store.reset()
      // `auto` looks like one of the others, whichever the system asks for; motion then has no pair.
      const same = key === 'theme' ? 1 : 0
      expect(new Set(seen).size, key).toBe(values.length - same)
    }
  })

  it('remembers a choice, and gives back what it was', async () => {
    const store = useLook()
    store.set('accent', 'blue')
    store.set('rail', 'slim')
    await nextTick()
    expect(parseLook(localStorage.getItem(LOOK_KEY))).toMatchObject({ accent: 'blue', rail: 'slim' })
    expect(store.isDefault).toBe(false)

    const before = store.reset()
    expect(store.isDefault).toBe(true)
    store.restore(before)
    expect(store.look).toMatchObject({ accent: 'blue', rail: 'slim' })
  })

  it('grows and shrinks by one step, and not beyond the ends', () => {
    const store = useLook()
    const sizes = (['larger', 'larger', 'smaller', 'smaller', 'smaller', 'normal'] as const).map((how) => {
      store.resize(how)
      return store.look.size
    })
    expect(sizes).toEqual([110, 110, 100, 90, 90, 100])
  })

  it('has a wallpaper of its own for every tone', () => {
    const wall = (tone: Tone) => paletteOf({ dark: true, accent: 'coral', tone, moreContrast: false }).wallpaper
    const walls = (Object.keys(TONES) as Tone[]).map(wall)
    expect(new Set(walls).size).toBe(walls.length)
  })
})
