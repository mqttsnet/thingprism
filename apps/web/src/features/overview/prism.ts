/**
 * Where the light goes: a beam meets the prism and leaves it as one ray per band, each ending exactly
 * where that band's bar begins. Only numbers here; PrismRays.vue draws them.
 */
export const BAND_HEIGHT = 62
/** From the top of a band to the middle of its bar. */
const BAR_OFFSET = 43
/** Half the thickness of a ray where it leaves the glass, and where it becomes the bar. */
const THIN = 1.6
const THICK = 6

export interface Point {
  x: number
  y: number
}

export interface Ray {
  /** The outline from the glass to the bar, and the line inside the glass that leads to it. */
  outline: string
  inner: string
  start: Point
}

export interface PrismGeometry {
  width: number
  height: number
  scale: number
  /** The prism's own coordinates to those of the drawing. */
  x: (value: number) => number
  y: (value: number) => number
  triangle: string
  rays: Ray[]
  /** Where the beam comes from, meets the glass and leaves it: the path of the pulse. */
  beam: string
  pulse: string
}

const round = (value: number) => Math.round(value * 100) / 100

export function prismGeometry(bands: number, small: boolean): PrismGeometry {
  const width = small ? 128 : 244
  const scale = small ? 0.56 : 1
  const height = Math.max(BAND_HEIGHT * bands, 150)
  const centreX = small ? 52 : 112
  const centreY = height / 2 + 12
  const x = (value: number) => round(centreX + value * scale)
  const y = (value: number) => round(centreY + value * scale)
  /** A point on the right face of the glass, 0 at its top and 1 at its foot. */
  const face = (at: number): Point => ({ x: x(14 + at * 34), y: y(-34 + at * 66) })

  const rays = Array.from({ length: bands }, (_, i): Ray => {
    const start = face(bands > 1 ? 0.16 + (0.56 * i) / (bands - 1) : 0.42)
    const end = BAND_HEIGHT * i + BAR_OFFSET + (height - BAND_HEIGHT * bands) / 2
    const bend = (width - start.x) * 0.5
    const thin = THIN * scale
    const [near, far] = [round(start.x + bend), round(width - bend)]
    const [top, bottom] = [round(start.y - thin), round(start.y + thin)]
    return {
      start,
      outline:
        `M${start.x} ${top}C${near} ${top} ${far} ${end - THICK} ${width} ${end - THICK}` +
        `V${end + THICK}C${far} ${end + THICK} ${near} ${bottom} ${start.x} ${bottom}Z`,
      inner: `M${x(-28)} ${y(4)}L${start.x} ${start.y}`,
    }
  })

  const middle = face(0.42)
  return {
    width,
    height,
    scale,
    x,
    y,
    rays,
    beam: `M0 ${y(9)}L${x(-31)} ${y(4)}`,
    pulse: `M0 ${y(9)}L${x(-31)} ${y(4)}L${middle.x} ${middle.y}`,
    triangle:
      `M${x(0)} ${y(-66)}Q${x(4)} ${y(-66)} ${x(7)} ${y(-60)}L${x(62)} ${y(41)}Q${x(66)} ${y(50)} ${x(56)} ${y(50)}` +
      `H${x(-56)}Q${x(-66)} ${y(50)} ${x(-62)} ${y(41)}L${x(-7)} ${y(-60)}Q${x(-4)} ${y(-66)} ${x(0)} ${y(-66)}Z`,
  }
}
