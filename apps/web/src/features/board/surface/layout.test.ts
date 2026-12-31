import { describe, expect, it } from 'vitest'

import type { BoardSize } from '../content'
import { columnsOf, GAP, nearestOrder, nearestSize, pack, sizeOf, UNIT } from './layout'

const items = (...sizes: BoardSize[]) => sizes.map((size, i) => ({ id: String(i), size }))
const STEP = UNIT + GAP
const cells = (sizes: BoardSize[], columns: number) => pack(items(...sizes), columns).at.map(({ x, y }) => [x / STEP, y / STEP])
const ids = (list: readonly { id: string }[]) => list.map((i) => i.id).join('')

describe('packing', () => {
  it('fills from the upper left and never lets two cards overlap', () => {
    expect(cells(['m', 's', 's', 'm'], 2)).toEqual([[0, 0], [0, 1], [1, 1], [0, 2]])
    expect(cells(['s', 'l', 's', 's'], 3)).toEqual([[0, 0], [1, 0], [0, 1], [0, 2]])
  })

  it('puts a later small card into a hole', () => {
    expect(cells(['s', 'm', 's'], 2)).toEqual([[0, 0], [0, 1], [1, 0]])
  })

  it('is as large as what lies in it', () => {
    expect(pack(items('s'), 4)).toMatchObject({ w: UNIT, h: UNIT })
    expect(pack(items('l'), 2)).toMatchObject({ w: 2 * UNIT + GAP, h: 2 * UNIT + GAP })
    expect(pack([], 2)).toMatchObject({ w: UNIT, h: UNIT })
  })

  it('gives a wide card the two columns it needs', () => {
    expect(columnsOf({ columns: 1, items: items('s', 'm') as never })).toBe(2)
    expect(columnsOf({ columns: 1, items: items('s') as never })).toBe(1)
    expect(columnsOf({ columns: 4, items: items('m') as never })).toBe(4)
  })
})

describe('dragging', () => {
  const list = items('m', 's', 's', 'm')

  it('puts a card where it is held', () => {
    expect(ids(nearestOrder(list, '3', 2, UNIT, UNIT / 2))).toBe('3012')
    expect(ids(nearestOrder(list, '1', 2, STEP + UNIT / 2, STEP + UNIT / 2))).toBe('0213')
  })

  it('stays where it is as long as no other place is nearer', () => {
    expect(ids(nearestOrder(list, '1', 2, UNIT / 2 + 10, STEP + UNIT / 2 - 10))).toBe('0123')
  })

  it('leaves the list alone for a card that is not in it', () => {
    expect(ids(nearestOrder(list, '9', 2, 0, 0))).toBe('0123')
  })

  it('takes the size nearest to the pulled corner', () => {
    const { w, h } = sizeOf('s')
    expect(nearestSize(['s', 'm'], w + 20, h)).toBe('s')
    expect(nearestSize(['s', 'm'], w + 90, h + 30)).toBe('m')
    expect(nearestSize(['m', 'l'], 2 * w, 2 * h)).toBe('l')
  })
})
