import { describe, expect, it } from 'vitest'

import { BAND_HEIGHT, prismGeometry } from './prism'

describe('the prism', () => {
  it('ends every ray at the middle of its bar', () => {
    const { rays, width } = prismGeometry(4, false)
    expect(rays).toHaveLength(4)
    rays.forEach((ray, i) => {
      const middle = BAND_HEIGHT * i + 43
      expect(ray.outline).toContain(`${width} ${middle - 6}V${middle + 6}`)
    })
  })

  it('centres a single band, and never shrinks below the glass', () => {
    const one = prismGeometry(1, false)
    expect(one.height).toBe(150)
    expect(one.rays[0]!.outline).toContain(`V${43 + (150 - BAND_HEIGHT) / 2 + 6}`)
    expect(prismGeometry(0, false).rays).toEqual([])
  })

  it('fans out downwards from the right face of the glass', () => {
    const starts = prismGeometry(6, true).rays.map((ray) => ray.start.y)
    expect([...starts].sort((a, b) => a - b)).toEqual(starts)
  })
})
