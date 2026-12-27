import { describe, expect, it } from 'vitest'

import { curve, exitPoint, pointAt, stageOf, way, widthOf } from './geometry'

const stage = stageOf(400, 320)

describe('the way of the light', () => {
  it('begins at the source, passes the prism and ends at the account', () => {
    const w = way(stage, 40, 300, 0.5)
    expect(w.points[0]).toEqual([2, 40])
    expect(w.points.at(-1)).toEqual([397, 300])
    expect(pointAt(w, w.prism)[0]).toBeCloseTo(stage.cx - 27)
    expect(w.points[w.exit]).toEqual(exitPoint(stage, 0.5))
  })

  it('never turns back', () => {
    const xs = way(stage, 300, 20, 0).points.map(([x]) => x)
    expect(xs.every((x, i) => i === 0 || x >= xs[i - 1]!)).toBe(true)
  })

  it('has a point for every distance, and its ends beyond them', () => {
    const w = way(stage, 40, 40, 0)
    expect(pointAt(w, -5)).toEqual(w.points[0])
    expect(pointAt(w, w.length + 50)).toEqual(w.points.at(-1))
    const [x] = pointAt(w, w.length / 2)
    expect(x).toBeGreaterThan(100)
    expect(x).toBeLessThan(300)
  })

  it('leaves and arrives level', () => {
    const c = curve([0, 0], [100, 80], 20)
    expect(c[1]![1]).toBeLessThan(2)
    expect(c.at(-2)![1]).toBeGreaterThan(78)
  })

  it('spreads the accounts along the prism in their order', () => {
    const ys = [0, 0.5, 1].map((place) => exitPoint(stage, place)[1])
    expect(ys[0]).toBeLessThan(ys[1]!)
    expect(ys[1]).toBeLessThan(ys[2]!)
  })
})

describe('the width of a line', () => {
  it('follows the tokens of the last minute, within limits', () => {
    expect(widthOf(0)).toBe(1.1)
    expect(widthOf(700)).toBeLessThan(widthOf(3000))
    expect(widthOf(1_000_000)).toBe(7)
  })
})
