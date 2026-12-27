import { describe, expect, it, vi } from 'vitest'

import { remember, rememberById } from './remember'

describe('remember', () => {
  it('works something out once for the same things', () => {
    const work = vi.fn((a: object, n: number) => ({ a, n }))
    const asked = remember(work)
    const a = {}
    expect(asked(a, 1)).toBe(asked(a, 1))
    expect(work).toHaveBeenCalledTimes(1)
    expect(asked({}, 1)).not.toBe(asked(a, 1))
    expect(asked(a, 2).n).toBe(2)
  })

  it('gives a new list a new map', () => {
    const byId = rememberById<{ id: string }>()
    const list = [{ id: 'a' }]
    expect(byId(list)).toBe(byId(list))
    expect(byId([{ id: 'b' }]).has('a')).toBe(false)
    expect(byId(undefined).size).toBe(0)
  })
})
