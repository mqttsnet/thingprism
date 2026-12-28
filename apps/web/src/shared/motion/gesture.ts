/** The physics of a drag, apart from the page, so it can be tested. Distances in px, speeds in px/s. */

export interface Sample {
  at: number
  position: number
}

/** Speed at release from the last 100 ms of pointer positions; 0 when the pointer had stopped. */
export function releaseVelocity(samples: readonly Sample[], now: number): number {
  const recent = samples.filter((s) => now - s.at < 100)
  const first = recent[0]
  const last = recent.at(-1)
  if (!first || !last || first === last) return 0
  return ((last.position - first.position) / Math.max(8, last.at - first.at)) * 1000
}

/** How far a thrown thing would still travel (exponential decay, as scrolling does). */
export function project(velocity: number, deceleration = 0.99): number {
  return ((velocity / 1000) * deceleration) / (1 - deceleration)
}

/** Past an edge things follow the finger less and less instead of stopping dead. */
export function rubberband(overshoot: number, dimension: number, constant = 0.55): number {
  return (overshoot * dimension * constant) / (dimension + constant * Math.abs(overshoot))
}

/** `value` inside [min, max], with resistance beyond. */
export function resist(value: number, min: number, max: number, dimension: number): number {
  if (value < min) return min + rubberband(value - min, dimension)
  if (value > max) return max + rubberband(value - max, dimension)
  return value
}

export interface Box {
  top: number
  height: number
}

/**
 * Sorting by dragging: where row `from` lands after moving by `delta`, and which way each other row
 * makes room (-1 up, 1 down, 0 stays).
 */
export function sortPosition(boxes: readonly Box[], from: number, delta: number): { to: number; shifts: number[] } {
  const own = boxes[from]!
  const middle = own.top + own.height / 2 + delta
  let to = from
  const shifts = boxes.map((box, i) => {
    if (i === from) return 0
    const centre = box.top + box.height / 2
    const shift = i > from && middle > centre ? -1 : i < from && middle < centre ? 1 : 0
    to -= shift
    return shift
  })
  return { to, shifts }
}

/** `list` with the entry at `from` taken out and put back at `to`. */
export function moved<T>(list: readonly T[], from: number, to: number): T[] {
  const next = [...list]
  next.splice(to, 0, ...next.splice(from, 1))
  return next
}
