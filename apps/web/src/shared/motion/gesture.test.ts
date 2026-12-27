import { describe, expect, it } from 'vitest'

import { moved, project, releaseVelocity, resist, rubberband, sortPosition } from './gesture'

describe('releaseVelocity', () => {
  it('uses only the last moments of the drag', () => {
    const samples = [
      { at: 0, position: 0 },
      { at: 900, position: 500 },
      { at: 950, position: 550 },
    ]
    expect(releaseVelocity(samples, 960)).toBeCloseTo(1000)
  })

  it('is zero when the pointer rested before it let go', () => {
    const samples = [
      { at: 0, position: 0 },
      { at: 10, position: 80 },
    ]
    expect(releaseVelocity(samples, 500)).toBe(0)
    expect(releaseVelocity([], 0)).toBe(0)
  })
})

describe('project and resist', () => {
  it('carries a flick further than where it was released', () => {
    expect(project(1000)).toBeCloseTo(99)
    expect(project(-1000)).toBeCloseTo(-99)
  })

  it('resists more the further it is pulled', () => {
    expect(rubberband(100, 400)).toBeLessThan(100)
    expect(rubberband(400, 400) / 400).toBeLessThan(rubberband(100, 400) / 100)
    expect(resist(50, 0, 100, 400)).toBe(50)
    expect(resist(-50, 0, 100, 400)).toBeGreaterThan(-50)
    expect(resist(150, 0, 100, 400)).toBeLessThan(150)
  })
})

describe('sortPosition', () => {
  const boxes = [
    { top: 0, height: 50 },
    { top: 50, height: 50 },
    { top: 100, height: 30 },
    { top: 130, height: 50 },
  ]

  it('stays until it has passed the middle of a neighbour', () => {
    expect(sortPosition(boxes, 0, 20)).toEqual({ to: 0, shifts: [0, 0, 0, 0] })
    expect(sortPosition(boxes, 0, 60)).toEqual({ to: 1, shifts: [0, -1, 0, 0] })
  })

  it('moves up and down over rows of different height', () => {
    expect(sortPosition(boxes, 3, -200)).toEqual({ to: 0, shifts: [1, 1, 1, 0] })
    expect(sortPosition(boxes, 0, 100).to).toBe(2)
  })

  it('moves an entry in a list', () => {
    expect(moved(['a', 'b', 'c'], 0, 2)).toEqual(['b', 'c', 'a'])
    expect(moved(['a', 'b', 'c'], 2, 0)).toEqual(['c', 'a', 'b'])
  })
})
