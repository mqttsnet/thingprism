import type { BoardItem, BoardLook, BoardSize } from '../content'

/** Where the cards lie: a grid of squares, filled from the upper left. Lengths in the px the styles are written in. */
export const UNIT = 132
export const GAP = 10
export const CORNER = 22

/** Columns and rows a size takes. */
export const SPANS: Record<BoardSize, readonly [columns: number, rows: number]> = { s: [1, 1], m: [2, 1], l: [2, 2] }

export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

export interface Packed {
  at: Rect[]
  w: number
  h: number
}

const length = (units: number) => units * UNIT + (units - 1) * GAP

export const sizeOf = (size: BoardSize): { w: number; h: number } => ({ w: length(SPANS[size][0]), h: length(SPANS[size][1]) })

/** A wide card needs two columns, whatever was chosen. */
export const columnsOf = ({ columns, items }: Pick<BoardLook, 'columns' | 'items'>): number =>
  items.some((item) => SPANS[item.size][0] > 1) ? Math.max(2, columns) : columns

/** Each card in the first place it fits into, in the order of the list. */
export function pack(items: readonly Pick<BoardItem, 'size'>[], columns: number): Packed {
  const taken: boolean[][] = []
  let rows = 0
  const at = items.map(({ size }): Rect => {
    const [wide, high] = SPANS[size]
    const free = (row: number, column: number) => {
      for (let y = row; y < row + high; y++) for (let x = column; x < column + wide; x++) if (taken[y]?.[x]) return false
      return true
    }
    for (let row = 0; ; row++) {
      for (let column = 0; column + wide <= columns; column++) {
        if (!free(row, column)) continue
        for (let y = row; y < row + high; y++) for (let x = column; x < column + wide; x++) (taken[y] ??= [])[x] = true
        rows = Math.max(rows, row + high)
        return { x: column * (UNIT + GAP), y: row * (UNIT + GAP), w: length(wide), h: length(high) }
      }
    }
  })
  // No wider than what lies in it: a single small card needs no two columns.
  const w = at.reduce((most, r) => Math.max(most, r.x + r.w), 0)
  return { at, w: w || UNIT, h: length(Math.max(1, rows)) }
}

/** The order in which card `id` lies as near as possible to the point (its middle), the others making room. */
export function nearestOrder<T extends Pick<BoardItem, 'id' | 'size'>>(items: readonly T[], id: string, columns: number, x: number, y: number): T[] {
  const own = items.find((item) => item.id === id)
  if (!own) return [...items]
  const rest = items.filter((item) => item !== own)
  let best = { distance: Infinity, order: [...items] }
  for (let n = 0; n <= rest.length; n++) {
    const order = [...rest.slice(0, n), own, ...rest.slice(n)]
    const place = pack(order, columns).at[n]!
    const distance = Math.hypot(place.x + place.w / 2 - x, place.y + place.h / 2 - y)
    if (distance < best.distance - 1) best = { distance, order }
  }
  return best.order
}

/** The size out of `sizes` that comes nearest to a corner pulled to `w` × `h`. */
export function nearestSize<S extends BoardSize>(sizes: readonly S[], w: number, h: number): S {
  const off = (size: S) => Math.hypot(sizeOf(size).w - w, sizeOf(size).h - h)
  return sizes.reduce((best, size) => (off(size) < off(best) ? size : best))
}
