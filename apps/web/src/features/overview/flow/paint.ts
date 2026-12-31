import { FLOW } from '@/app/theme'

import type { FlowEngine, FlowSource, FlowTarget } from './engine'
import { REFUSED_COLOR, SWING_MS } from './engine'
import { idleWay, pointAt, widthOf, type Point, type Way } from './geometry'

/** Draws one frame. Lines say which way everything goes; light on them says that something runs. */
export interface PaintOptions {
  dark: boolean
  /** Grey for lines that belong to nobody. */
  base: string
  /** The row under the pointer: everything else steps back. */
  highlight: string | null
  /** Eased widths, kept between frames; the painter writes into it. */
  widths: Map<string, number>
  /** Made once and used for many frames; the painter fills it. */
  gradients: Map<string, CanvasGradient>
}

const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as [number, number, number]
function rgba(hex: string, alpha: number): string {
  const [r, g, b] = channels(hex)
  return `rgba(${r},${g},${b},${Math.max(0, Math.min(1, alpha))})`
}
export function mix(a: string, b: string, t: number): string {
  const [x, y] = [channels(a), channels(b)]
  return `#${x.map((v, i) => Math.round(v * (1 - t) + y[i]! * t).toString(16).padStart(2, '0')).join('')}`
}
const WHITE = FLOW.light

function line(c: CanvasRenderingContext2D, points: readonly Point[], from = 0, to = points.length - 1) {
  c.beginPath()
  c.moveTo(...points[from]!)
  for (let i = from + 1; i <= to; i++) c.lineTo(...points[i]!)
}
/** Colour and strength apart: no text has to be made and read for each piece of light. */
function dot(c: CanvasRenderingContext2D, [x, y]: Point, radius: number, fill: string, alpha: number) {
  c.fillStyle = fill
  c.globalAlpha = Math.max(0, Math.min(1, alpha))
  c.beginPath()
  c.arc(x, y, radius, 0, Math.PI * 2)
  c.fill()
  c.globalAlpha = 1
}

type Gradients = PaintOptions['gradients']
const MOST_GRADIENTS = 200
function kept(gradients: Gradients, key: string, make: () => CanvasGradient): CanvasGradient {
  let gradient = gradients.get(key)
  if (!gradient) {
    if (gradients.size >= MOST_GRADIENTS) gradients.clear()
    gradients.set(key, (gradient = make()))
  }
  return gradient
}
function fade(c: CanvasRenderingContext2D, gradients: Gradients, [x0]: Point, [x1]: Point, color: string, from: number, to: number) {
  return kept(gradients, `${x0}/${x1}/${color}/${from}/${to}`, () => {
    const gradient = c.createLinearGradient(x0, 0, x1, 0)
    gradient.addColorStop(0, rgba(color, from))
    gradient.addColorStop(1, rgba(color, to))
    return gradient
  })
}
/** Soft light around the point where the canvas's origin is. */
function halo(c: CanvasRenderingContext2D, gradients: Gradients, radius: number, color: string) {
  return kept(gradients, `halo/${color}`, () => {
    const gradient = c.createRadialGradient(0, 0, 0, 0, 0, radius)
    gradient.addColorStop(0, rgba(color, 0.55))
    gradient.addColorStop(1, rgba(color, 0))
    return gradient
  })
}

/** Answers whether a width is still easing, so another frame is needed. */
export function paint(c: CanvasRenderingContext2D, ratio: number, engine: FlowEngine, options: PaintOptions, now: number): boolean {
  const { stage } = engine
  if (!stage) return false
  c.setTransform(ratio, 0, 0, ratio, 0, 0)
  c.clearRect(0, 0, stage.width + 20, stage.height)
  c.lineCap = c.lineJoin = 'round'

  let easing = false
  const eased = (key: string, tokens: number) => {
    const wanted = widthOf(tokens)
    const now_ = options.widths.get(key) ?? 1.1
    const next = Math.abs(wanted - now_) < 0.03 ? wanted : now_ + (wanted - now_) * 0.09
    if (next !== wanted) easing = true
    options.widths.set(key, next)
    return next
  }
  const strength = (source: string, target: string) => (options.highlight && options.highlight !== source && options.highlight !== target ? 0.18 : 1)

  const used = new Set(engine.sources.map((s) => s.target))
  const targetTokens = new Map<string, number>()
  for (const source of engine.sources) targetTokens.set(source.target, (targetTokens.get(source.target) ?? 0) + source.tokens)
  for (const target of engine.targets) if (!used.has(target.key)) idle(c, engine, target, options)
  for (const source of engine.sources) {
    busy(c, engine, source, options, eased, targetTokens.get(source.target) ?? source.tokens, strength(source.id, source.target), now)
  }
  for (const target of engine.targets) end(c, engine, target, used.has(target.key), options.highlight, now)

  c.globalCompositeOperation = options.dark ? 'lighter' : 'source-over'
  for (const light of engine.lights) {
    if (light.from > now) continue
    if (light.kind === 'pulse') {
      const path = engine.idleWayOf(light.target)
      if (!path) continue
      const alpha = options.highlight && options.highlight !== light.target ? 0.25 : 0.85
      beam(c, options, path, light.at, light.color, alpha, false)
      continue
    }
    const path = engine.wayOf(light.source, light.target)
    if (!path) continue
    const alpha = strength(light.source, light.target)
    if (light.kind === 'request') {
      const returning = light.back !== undefined && light.color === REFUSED_COLOR
      beam(c, options, path, light.at, light.color, alpha, returning)
    } else {
      const seen = Math.min(1, light.at / 26, (path.length - light.at) / 14 + 0.2)
      dot(c, pointAt(path, light.at), light.size, options.dark ? mix(light.color, WHITE, 0.35) : mix(light.color, FLOW.ink, 0.12), 0.95 * alpha * seen)
    }
  }
  c.globalCompositeOperation = 'source-over'
  return easing
}

/** An account nobody uses: a pale line, broken when it cannot be used. */
function idle(c: CanvasRenderingContext2D, engine: FlowEngine, target: FlowTarget, { base, highlight }: PaintOptions) {
  const place = engine.placeOf(target.key)
  if (!place || !engine.stage) return
  if (target.resting) c.setLineDash([2, 5])
  line(c, idleWay(engine.stage, place.y, place.place))
  c.strokeStyle = rgba(target.resting ? base : target.color, (target.resting ? 0.22 : 0.26) * (highlight === target.key ? 3 : highlight ? 0.3 : 1))
  c.lineWidth = 1
  c.stroke()
  c.setLineDash([])
}

function busy(
  c: CanvasRenderingContext2D,
  engine: FlowEngine,
  source: FlowSource,
  { dark, base, gradients }: PaintOptions,
  eased: (key: string, tokens: number) => number,
  targetTokens: number,
  alpha: number,
  now: number,
) {
  let path = engine.wayOf(source.id, source.target)
  if (!path) return
  let { color } = source
  const swing = engine.swings.get(source.id)
  const place = engine.placeOf(source.target)
  if (swing && place) {
    const t = Math.min(1, (now - swing.since) / SWING_MS)
    const settled = 1 - (1 - t) ** 4
    path = engine.wayOf(source.id, source.target, swing.y + (place.y - swing.y) * settled) ?? path
    color = mix(swing.color, color, settled)
  }
  const works = source.state === 'busy' || source.state === 'opening' || source.state === 'switching'
  const { points, exit } = path
  const soft = works ? mix(color, WHITE, dark ? 0.55 : 0.35) : base

  line(c, points, 0, exit - 1)
  c.strokeStyle = fade(c, gradients, points[0]!, points[exit - 1]!, soft, (works ? 0.12 : 0.2) * alpha, (works ? 0.75 : 0.3) * alpha)
  const width = eased(`source:${source.id}`, source.tokens)
  c.lineWidth = width
  c.stroke()
  line(c, points, exit - 1, exit)
  c.strokeStyle = rgba(color, (works ? 0.5 : 0.2) * alpha)
  c.lineWidth = Math.min(2, width)
  c.stroke()

  // The proxy is down: the line ends on its way, with a cross.
  const cut = source.state === 'cut'
  const last = cut ? exit + Math.round((points.length - 1 - exit) * 0.62) : points.length - 1
  line(c, points, exit, last)
  c.strokeStyle = fade(c, gradients, points[exit]!, points.at(-1)!, color, (works ? 0.55 : 0.28) * alpha, (works ? 0.95 : 0.4) * alpha)
  c.lineWidth = eased(`target:${source.target}`, targetTokens)
  c.stroke()
  if (cut) cross(c, points[last]!, alpha)
}

function cross(c: CanvasRenderingContext2D, [x, y]: Point, alpha: number) {
  c.strokeStyle = rgba(REFUSED_COLOR, alpha)
  c.lineWidth = 1.8
  c.beginPath()
  c.moveTo(x + 3, y - 4)
  c.lineTo(x + 11, y + 4)
  c.moveTo(x + 11, y - 4)
  c.lineTo(x + 3, y + 4)
  c.stroke()
}

/** Where a line arrives; it breathes while an answer is awaited or softly highlights on hover. */
function end(c: CanvasRenderingContext2D, engine: FlowEngine, target: FlowTarget, used: boolean, highlight: string | null, now: number) {
  const place = engine.placeOf(target.key)
  if (!place || !engine.stage) return
  const node = engine.nodes.get(target.key)
  const color = node?.kind === 'refused' ? REFUSED_COLOR : target.color
  const at: Point = [engine.stage.width - 4, place.y]
  const focused = highlight === target.key
  dot(c, at, used || focused ? 3.5 : 2.4, color, target.resting ? (focused ? 0.6 : 0.3) : used || focused ? 1 : 0.55)
  if (focused && !node) dot(c, at, 7, color, 0.2)
  if (!node) return
  const seconds = (now - node.since) / 1000
  const waiting = node.kind === 'waiting'
  const glow = waiting ? 0.5 + 0.5 * Math.sin(seconds * 5) : Math.max(0, 1 - seconds * 1.6)
  dot(c, at, 5 + 6 * (waiting ? glow : 1 - glow), color, 0.22 * glow)
}

const SEGMENTS = 14
const GLOW = 11
/** A long light with a tail; white before the prism, in the account's colour behind it. */
function beam(
  c: CanvasRenderingContext2D,
  { dark, gradients }: PaintOptions,
  path: Way,
  at: number,
  color: string,
  alpha: number,
  returning: boolean,
) {
  const progress = returning ? path.length - at : at
  const tail = Math.min(74, 20 + Math.max(0, progress) * 0.4)
  const white = mix(color, WHITE, dark ? 0.6 : 0.12)
  // Round ends would lie on each other and look like the dots of an answer.
  c.lineCap = 'butt'
  for (let i = 0; i < SEGMENTS; i++) {
    const start = returning ? at + tail * (1 - i / SEGMENTS) : at - tail * (1 - i / SEGMENTS)
    const endAt = returning ? start - tail / SEGMENTS - 0.25 : start + tail / SEGMENTS + 0.25
    if (returning ? start < 0 || endAt > path.length : endAt < 0 || start > path.length) continue
    const sample = Math.max(0, Math.min(path.length, start))
    c.strokeStyle = path.prism > 0 && sample < path.prism ? white : color
    c.globalAlpha = ((i + 1) / SEGMENTS) ** 1.7 * alpha
    c.lineWidth = 1 + (2.2 * i) / SEGMENTS
    c.beginPath()
    c.moveTo(...pointAt(path, Math.max(0, Math.min(path.length, start))))
    c.lineTo(...pointAt(path, Math.max(0, Math.min(path.length, endAt))))
    c.stroke()
  }
  c.lineCap = 'round'
  const head = pointAt(path, at)
  c.translate(...head)
  c.fillStyle = halo(c, gradients, GLOW, path.prism > 0 && at < path.prism ? white : color)
  c.globalAlpha = alpha
  c.fillRect(-GLOW, -GLOW, GLOW * 2, GLOW * 2)
  c.translate(-head[0], -head[1])
  dot(c, head, 2, dark ? WHITE : color, alpha)
}
