import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { APPEARANCE_KEY, useAppearance } from './appearance'

describe('appearance', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('cycles auto → light → dark → auto and remembers explicit choices only', () => {
    const appearance = useAppearance()
    expect(appearance.mode).toBe('auto')

    appearance.cycle()
    expect(appearance.mode).toBe('light')
    expect(appearance.dark).toBe(false)
    expect(localStorage.getItem(APPEARANCE_KEY)).toBe('light')

    appearance.cycle()
    expect(appearance.dark).toBe(true)
    expect(localStorage.getItem(APPEARANCE_KEY)).toBe('dark')

    appearance.cycle()
    expect(appearance.mode).toBe('auto')
    expect(localStorage.getItem(APPEARANCE_KEY)).toBeNull()
  })

  it('restores the saved mode', () => {
    localStorage.setItem(APPEARANCE_KEY, 'dark')
    expect(useAppearance().dark).toBe(true)
  })
})
