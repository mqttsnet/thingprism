/** Where a panel goes that belongs to a button. All in screen pixels, as `getBoundingClientRect` gives them. */
export interface Anchor {
  left: number
  right: number
  top: number
  bottom: number
}

export interface Placement {
  /** Which side of the panel is flush with the button, and how far that side is from the screen's edge. */
  side: 'left' | 'right'
  inset: number
  /** Opens upwards near the lower edge. */
  up: boolean
  /** Distance of the panel's near edge from the top (or, upwards, from the bottom) of the screen. */
  offset: number
  /** Where the button is along the panel, from that side: the panel grows out of it. */
  origin: number
}

const GAP = 6
const EDGE = 8

/** Flush with the button's outer side, growing towards the middle; upwards in the lower half. */
export function placeAt(at: Anchor, screen: { width: number; height: number }): Placement {
  const middle = (at.left + at.right) / 2
  const side = middle > screen.width / 2 ? 'right' : 'left'
  const inset = Math.max(EDGE, side === 'right' ? screen.width - at.right : at.left)
  const up = (at.top + at.bottom) / 2 > screen.height / 2
  return {
    side,
    inset,
    up,
    offset: up ? screen.height - at.top + GAP : at.bottom + GAP,
    origin: side === 'right' ? screen.width - inset - middle : middle - inset,
  }
}
