/** Where the light runs: from a source through the prism to an account. Pure numbers, in px. */
export type Point = readonly [number, number]

export interface Stage {
  width: number
  height: number
  /** The prism's middle, and how large it is drawn. */
  cx: number
  cy: number
  scale: number
}

/** A path as points with the distance from its beginning at each. */
export interface Way {
  points: Point[]
  distances: number[]
  length: number
  /** Where it enters the prism, and the first point behind it. */
  prism: number
  exit: number
}

const IN_STEPS = 26
const OUT_STEPS = 34

/** The stage for a canvas of this size: narrow ones have a smaller prism. */
export function stageOf(width: number, height: number): Stage {
  return { width, height, cx: width * 0.45, cy: height / 2, scale: width < 300 ? 0.72 : width < 380 ? 0.86 : 1 }
}

/** A curve that leaves and arrives level. */
export function curve([x0, y0]: Point, [x1, y1]: Point, steps: number): Point[] {
  const reach = (x1 - x0) * 0.55
  return Array.from({ length: steps + 1 }, (_, i) => {
    const t = i / steps
    const u = 1 - t
    const [a, b, c, d] = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t]
    return [a * x0 + b * (x0 + reach) + c * (x1 - reach) + d * x1, a * y0 + b * y0 + c * y1 + d * y1] as const
  })
}

/** Where light leaves the prism for the account at `place` (0 the first, 1 the last): spread like colours. */
export function exitPoint({ cx, cy, scale }: Stage, place: number): Point {
  const along = 0.12 + 0.7 * place
  return [cx + (14 + 34 * along) * scale, cy + (-34 + 66 * along) * scale]
}

/** From the prism to an account that nobody uses now. */
export function idleWay(stage: Stage, targetY: number, place: number): Point[] {
  return curve(exitPoint(stage, place), [stage.width - 3, targetY], OUT_STEPS)
}

export function way(stage: Stage, sourceY: number, targetY: number, place: number): Way {
  const entry: Point = [stage.cx - 27 * stage.scale, stage.cy + 6 * stage.scale]
  const points = [...curve([2, sourceY], entry, IN_STEPS), ...idleWay(stage, targetY, place)]
  const distances = [0]
  for (let i = 1; i < points.length; i++) {
    const [a, b] = [points[i - 1]!, points[i]!]
    distances.push(distances[i - 1]! + Math.hypot(b[0] - a[0], b[1] - a[1]))
  }
  return { points, distances, length: distances.at(-1)!, prism: distances[IN_STEPS]!, exit: IN_STEPS + 1 }
}

/** The point `distance` along a way; its ends beyond them. */
export function pointAt({ points, distances, length }: Way, distance: number): Point {
  if (distance <= 0) return points[0]!
  if (distance >= length) return points.at(-1)!
  let i = 1
  while (distances[i]! < distance) i += 1
  const [a, b] = [points[i - 1]!, points[i]!]
  const t = (distance - distances[i - 1]!) / (distances[i]! - distances[i - 1]! || 1)
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
}

/** Line width for the tokens of the last minute: a hairline at rest, never thicker than 7 px. */
export function widthOf(tokens: number): number {
  return tokens > 0 ? 1.6 + 5.4 * Math.sqrt(Math.min(1, tokens / 7000)) : 1.1
}
