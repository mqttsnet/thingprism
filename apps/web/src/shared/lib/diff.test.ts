import { describe, expect, it } from 'vitest'

import { diffText, tokenize } from './diff'

describe('diffText', () => {
  it('keeps Latin words whole and splits Chinese by character', () => {
    expect(tokenize('Hello 世界!')).toEqual(['Hello', ' ', '世', '界', '!'])
  })

  it('marks what was removed and added', () => {
    expect(diffText('这个杯子很好看', '这只杯子十分好看')).toEqual([
      { type: 'same', text: '这' },
      { type: 'remove', text: '个' },
      { type: 'add', text: '只' },
      { type: 'same', text: '杯子' },
      { type: 'remove', text: '很' },
      { type: 'add', text: '十分' },
      { type: 'same', text: '好看' },
    ])
  })

  it('rebuilds both sides', () => {
    const before = 'The kiln reached 1280 degrees today.'
    const after = 'Today the kiln reached 1300 degrees.'
    const parts = diffText(before, after)
    expect(parts.filter((p) => p.type !== 'add').map((p) => p.text).join('')).toBe(before)
    expect(parts.filter((p) => p.type !== 'remove').map((p) => p.text).join('')).toBe(after)
  })

  it('handles empty sides', () => {
    expect(diffText('', '新')).toEqual([{ type: 'add', text: '新' }])
    expect(diffText('旧', '')).toEqual([{ type: 'remove', text: '旧' }])
    expect(diffText('', '')).toEqual([])
  })
})
