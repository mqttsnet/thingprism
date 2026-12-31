import type { BoardSide } from './content'

/** Where the board lies on a page: how far from its corner, so that it stays there in a window of another size. */
export interface Place extends BoardSide {
  dx: number
  dy: number
}

interface Size {
  width: number
  height: number
}

export function readPlace(saved: string): Place | null {
  try {
    const { x, y, dx, dy } = JSON.parse(saved) as Place
    return (x === 'left' || x === 'right') && (y === 'top' || y === 'bottom') && Number.isFinite(dx) && Number.isFinite(dy) ? { x, y, dx, dy } : null
  } catch {
    return null
  }
}

export const placeOf = (at: { x: number; y: number }, side: BoardSide, size: Size, room: Size): Place => ({
  ...side,
  dx: Math.round(side.x === 'left' ? at.x : room.width - size.width - at.x),
  dy: Math.round(side.y === 'top' ? at.y : room.height - size.height - at.y),
})

/** Null: nobody has put it anywhere. */
export const placeIn = (place: Place | null, size: Size, room: Size): { x: number; y: number } | null =>
  place && {
    x: place.x === 'left' ? place.dx : room.width - size.width - place.dx,
    y: place.y === 'top' ? place.dy : room.height - size.height - place.dy,
  }
