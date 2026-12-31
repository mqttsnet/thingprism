import { describe, expect, it } from 'vitest'

import { parsePinned, pinnedFirst, togglePinned } from './pinned'

describe('pinned favorites helper', () => {
  it('parses, toggles and keeps pinned items first stably', () => {
    const first = togglePinned('', 'a')
    expect(first).toBe('a')
    const second = togglePinned(first, 'c')
    expect([...parsePinned(second)]).toEqual(['a', 'c'])
    expect(togglePinned(second, 'a')).toBe('c')

    const items = [{ id: 'b' }, { id: 'a' }, { id: 'd' }, { id: 'c' }]
    expect(pinnedFirst(items, parsePinned(second)).map((i) => i.id)).toEqual(['a', 'c', 'b', 'd'])
  })
})
