import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { createSpring, followPointer } from './spring'

const FRAME = 1000 / 60
beforeEach(() => {
  vi.useFakeTimers()
  let time = 0
  vi.stubGlobal('requestAnimationFrame', (work: (at: number) => void) => setTimeout(() => work((time += FRAME)), FRAME))
  vi.stubGlobal('cancelAnimationFrame', (id: number) => clearTimeout(id))
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})
const frames = (count: number) => vi.advanceTimersByTime(FRAME * count + 1)

describe('a spring', () => {
  it('comes to rest exactly where it was sent, and says so once', () => {
    const rest = vi.fn()
    const spring = createSpring({ x: 0 }, () => undefined)
    spring.to({ x: 100 }, { rest })
    frames(200)
    expect(spring.now.x).toBe(100)
    expect(rest).toHaveBeenCalledOnce()
  })

  it('does not swing past its place unless it was thrown', () => {
    const seen: number[] = []
    const spring = createSpring({ x: 0 }, ({ x }) => seen.push(x))
    spring.to({ x: 100 })
    frames(200)
    expect(Math.max(...seen)).toBeLessThanOrEqual(100)
    seen.length = 0
    spring.set({ x: 0 })
    spring.to({ x: 100 }, { damping: 0.7 })
    frames(200)
    expect(Math.max(...seen)).toBeGreaterThan(100)
  })

  it('goes on with the speed of the hand', () => {
    const seen: number[] = []
    const spring = createSpring({ x: 0 }, ({ x }) => seen.push(x))
    spring.to({ x: 0 }, { speed: { x: 600 } })
    frames(3)
    expect(seen[0]).toBeGreaterThan(5)
  })

  it('turns round without a jolt when it is sent elsewhere on its way', () => {
    const seen: number[] = []
    const rest = vi.fn()
    const spring = createSpring({ x: 0 }, ({ x }) => seen.push(x))
    spring.to({ x: 100 }, { rest })
    frames(5)
    const [before, last] = seen.slice(-2) as [number, number]
    spring.to({ x: 0 })
    frames(1)
    // It still moves on for a moment, no faster than it did.
    expect(seen.at(-1)).toBeGreaterThan(last)
    expect(seen.at(-1)! - last).toBeLessThan(last - before)
    frames(200)
    expect(spring.now.x).toBe(0)
    expect(rest).not.toHaveBeenCalled()
  })

  it('is simply there for who wants no motion', () => {
    const rest = vi.fn()
    const spring = createSpring({ x: 0, y: 5 }, () => undefined, () => true)
    spring.to({ x: 100 }, { speed: { x: 900 }, rest })
    expect(spring.now).toEqual({ x: 100, y: 5 })
    expect(rest).toHaveBeenCalledOnce()
  })
})

it('keeps only the last moments of a pointer', () => {
  const pointer = followPointer()
  for (const at of [0, 50, 120, 160]) pointer.add({ timeStamp: at, clientX: at, clientY: 0 })
  expect(pointer.samples('x')).toEqual([120, 160].map((at) => ({ at, position: at })))
})
