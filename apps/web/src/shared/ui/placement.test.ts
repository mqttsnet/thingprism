import { describe, expect, it } from 'vitest'

import { placeAt } from './placement'

const screen = { width: 1000, height: 800 }
const at = (left: number, top: number) => ({ left, right: left + 40, top, bottom: top + 30 })

describe('a panel at its button', () => {
  it('opens downwards from the top right, flush with the right side', () => {
    expect(placeAt(at(900, 10), screen)).toEqual({ side: 'right', inset: 60, up: false, offset: 46, origin: 20 })
  })

  it('opens upwards from the foot of the window, flush with the left side', () => {
    expect(placeAt(at(100, 760), screen)).toEqual({ side: 'left', inset: 100, up: true, offset: 46, origin: 20 })
  })

  it('stays inside the screen, still growing out of the button', () => {
    expect(placeAt(at(0, 760), screen)).toMatchObject({ side: 'left', inset: 8, origin: 12 })
    expect(placeAt(at(960, 10), screen)).toMatchObject({ side: 'right', inset: 8, origin: 12 })
  })
})
