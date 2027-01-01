import { describe, expect, it } from 'vitest'

import { landing } from './useGlide'

const BOUNDS = { left: 14, top: 40, right: 1000, bottom: 700 }

describe('where a thrown board comes to rest', () => {
  it('stays where it was let go, in the middle', () => {
    expect(landing({ x: 400, y: 300 }, { x: 0, y: 0 }, BOUNDS)).toEqual({ x: 400, y: 300 })
  })

  it('is drawn to an edge that is near', () => {
    expect(landing({ x: 60, y: 650 }, { x: 0, y: 0 }, BOUNDS)).toEqual({ x: 14, y: 700 })
    expect(landing({ x: 90, y: 625 }, { x: 0, y: 0 }, BOUNDS)).toEqual({ x: 90, y: 625 })
  })

  it('goes as far as its speed takes it, and not over the edge', () => {
    expect(landing({ x: 400, y: 300 }, { x: 2000, y: 0 }, BOUNDS).x).toBeCloseTo(598)
    expect(landing({ x: 400, y: 300 }, { x: 9000, y: -9000 }, BOUNDS)).toEqual({ x: 1000, y: 40 })
  })

  it('has a place even where there is no room for it', () => {
    expect(landing({ x: 5, y: 5 }, { x: 0, y: 0 }, { left: 14, top: 40, right: 14, bottom: 40 })).toEqual({ x: 14, y: 40 })
  })
})
