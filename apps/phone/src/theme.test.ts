import { describe, expect, it } from 'vitest'

import { darkPalette, lightPalette } from '@/app/theme'

import { contrast, ionicVariables } from './theme'

describe('phone colours', () => {
  it('come from the ThingPrism tokens', () => {
    const vars = ionicVariables(lightPalette)
    expect(vars['--ion-color-primary']).toBe(lightPalette.primary)
    expect(vars['--ion-color-secondary']).toBe(lightPalette.secondary)
    expect(vars['--ion-color-danger']).toBe(lightPalette.error)
    expect(vars['--ion-color-primary-rgb']).toBe('251, 150, 120')
    expect(vars['--ion-color-primary-contrast']).toBe('#ffffff')
    expect(vars['--ion-color-primary-shade']).toMatch(/^#[0-9a-f]{6}$/)
    expect(ionicVariables(darkPalette)['--ion-color-primary']).toBe(darkPalette.primary)
  })

  it('keep text readable on very light colours', () => {
    expect(contrast('#ffffff')).toBe('#000000')
    expect(contrast('#11142d')).toBe('#ffffff')
  })
})
