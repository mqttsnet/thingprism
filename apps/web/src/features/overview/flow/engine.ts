import { FLOW } from '@/app/theme'

import type { Stage, Way } from './geometry'
import { idleWay, way } from './geometry'

/**
 * What moves on the overview, apart from how it is drawn. A request is one long light to the right,
 * an answer a row of dots back to the left. Light runs only for things that happened, except in a
 * window that is at work: its program does not tell each request, so its light repeats calmly.
 */
export type SourceState = 'busy' | 'waiting' | 'idle' | 'open' | 'opening' | 'switching' | 'cut' | 'gone'

export interface FlowSource {
  id: string
  /** The row at the right it leads to: an account or a pool. */
  target: string
  state: SourceState
  color: string
  /** Tokens of the last minute: how wide its line is. */
  tokens: number
  /** At work without telling each request. */
  repeats: boolean
  /** Chooses an account anew for each request: its line follows, and what is on its way goes on. */
  roams: boolean
}

export interface FlowTarget {
  key: string
  color: string
  /** Cannot be used now: a broken, pale line. */
  resting: boolean
}

/** A row at the right, and the colour of the account behind it. */
export interface Aim {
  target: string
  color: string
}

export interface Light {
  kind: 'request' | 'answer' | 'pulse'
  source: string
  target: string
  color: string
  /** How far along its way, in px. */
  at: number
  /** Not before this moment (the dots of an answer follow each other). */
  from: number
  /** Tells the requests of one source apart. */
  id?: string
  /** Its answer was faster than its light: so many dots go back once it has arrived. */
  answered?: number
  /** It came to nothing: nobody has to be waited for. */
  failed?: boolean
  /** A request that was refused: back to the prism, then on to another account. */
  back?: Aim
  size: number
}

export interface Swing {
  y: number
  color: string
  since: number
}
export type Node = { kind: 'waiting' | 'arrived' | 'refused'; since: number }

const REQUEST_SPEED = 430
const ANSWER_SPEED = 250
const PULSE_SPEED = 460
const DOT_EVERY_MS = 95
const PULSE_STAGGER_MS = 55
const REPEAT_MS = 2600
/** What comes back with the first words of an answer. */
const FIRST_DOTS = 5
/** Longer than this without an answer, the account stops breathing. */
const WAIT_MS = 30_000
export const SWING_MS = 760
export const REFUSED_COLOR = FLOW.refused

export class FlowEngine {
  sources: readonly FlowSource[] = []
  targets: readonly FlowTarget[] = []
  stage: Stage | null = null
  lights: Light[] = []
  readonly swings = new Map<string, Swing>()
  readonly nodes = new Map<string, Node>()
  /** Whether light may move; without it lines and numbers still change. */
  still = false

  private sourceY = new Map<string, number>()
  private targetPlace = new Map<string, { y: number; place: number }>()
  private ways = new Map<string, Way>()
  private repeatAt = new Map<string, number>()

  /** Where the rows are. A new layout forgets the old ways. */
  layout(stage: Stage, sourceY: ReadonlyMap<string, number>, targetY: ReadonlyMap<string, number>) {
    this.stage = stage
    this.sourceY = new Map(sourceY)
    const last = Math.max(1, targetY.size - 1)
    this.targetPlace = new Map([...targetY].map(([key, y], i) => [key, { y, place: targetY.size > 1 ? i / last : 0.5 }]))
    this.ways.clear()
  }

  /** Who is there now. A source that leads somewhere else than before swings over. */
  show(sources: readonly FlowSource[], targets: readonly FlowTarget[], now: number) {
    const before = new Map(this.sources.map((s) => [s.id, s]))
    this.sources = sources
    this.targets = targets
    for (const source of sources) {
      const was = before.get(source.id)
      if (!was || was.target === source.target || source.roams) continue
      this.lights = this.lights.filter((l) => l.source !== source.id)
      const old = this.targetPlace.get(was.target)
      if (old && !this.still) this.swings.set(source.id, { y: old.y, color: was.color, since: now })
    }
    const ids = new Set(sources.map((s) => s.id))
    const targetKeys = new Set(targets.map((t) => t.key))
    this.lights = this.lights.filter((l) => (l.kind === 'pulse' ? targetKeys.has(l.target) : ids.has(l.source)))
    for (const id of this.repeatAt.keys()) if (!ids.has(id)) this.repeatAt.delete(id)
  }

  /** A way from the prism's right face to a target row, used by refresh pulses. */
  idleWayOf(target: string): Way | null {
    const to = this.targetPlace.get(target)
    if (!this.stage || !to) return null
    const key = `idle>${target}`
    let known = this.ways.get(key)
    if (!known) {
      const points = idleWay(this.stage, to.y, to.place)
      const distances = [0]
      for (let i = 1; i < points.length; i++) {
        const [a, b] = [points[i - 1]!, points[i]!]
        distances.push(distances[i - 1]! + Math.hypot(b[0] - a[0], b[1] - a[1]))
      }
      known = { points, distances, length: distances.at(-1)!, prism: 0, exit: 0 }
      this.ways.set(key, known)
    }
    return known
  }

  /** Sends a gentle refracted scan light from the prism to every ready target (e.g. on quota refresh). */
  pulse(now: number) {
    if (this.still || !this.stage) return
    let index = 0
    for (const target of this.targets) {
      if (target.resting) continue
      this.lights.push({
        kind: 'pulse',
        source: '',
        target: target.key,
        color: target.color,
        at: 0,
        from: now + index * PULSE_STAGGER_MS,
        size: 1.8,
      })
      index += 1
    }
  }

  /** Ambient glow strength for the glass prism behind the canvas (matches prototype `.glow`). */
  get glowOpacity(): number {
    const active = this.lights.length + (this.swings.size ? 4 : 0) + (this.nodes.size ? 2 : 0)
    return active > 0 ? Math.min(0.9, 0.3 + active * 0.025) : 0.16
  }

  placeOf(key: string) {
    return this.targetPlace.get(key)
  }

  /** The way of a source to a row; `y` instead of the row's own while it swings over. */
  wayOf(source: string, target: string, y?: number): Way | null {
    const from = this.sourceY.get(source)
    const to = this.targetPlace.get(target)
    if (!this.stage || from === undefined || !to) return null
    if (y !== undefined) return way(this.stage, from, y, to.place)
    const key = `${source}>${target}`
    let known = this.ways.get(key)
    if (!known) this.ways.set(key, (known = way(this.stage, from, to.y, to.place)))
    return known
  }

  /** A request went out, to this row. */
  request(sourceId: string, { target, color }: Aim, now: number, id?: string) {
    if (this.still || !this.sources.some((s) => s.id === sourceId)) return
    this.lights.push({ kind: 'request', source: sourceId, target, color, at: 0, from: now, size: 2, id })
  }

  /** The account did not take it: its light turns back to the prism and goes on to this one. */
  rerouted(sourceId: string, from: string, to: Aim, now: number, id?: string) {
    if (this.still || from === to.target || !this.sources.some((s) => s.id === sourceId)) return
    const light = this.lights.filter((l) => l.source === sourceId && l.target === from && l.kind === 'request' && l.id === id && !l.back).at(-1)
    if (light) {
      light.back = to
      return
    }
    const path = this.wayOf(sourceId, from)
    if (!path) return
    this.nodes.set(from, { kind: 'refused', since: now })
    this.lights.push({ kind: 'request', source: sourceId, target: from, color: REFUSED_COLOR, at: path.length, from: now, back: to, size: 2, id })
  }

  /** The answer begins: its account need not be waited for any more. */
  firstOutput(sourceId: string, from: Aim, now: number, id?: string) {
    this.answerWith(sourceId, from, FIRST_DOTS, now, id)
  }

  /** An answer is complete: more tokens, more dots. */
  answer(sourceId: string, from: Aim, tokens: number, now: number, id?: string) {
    this.answerWith(sourceId, from, Math.min(26, 8 + Math.round(Math.sqrt(Math.max(0, tokens)) / 6)), now, id)
  }

  /** It came to nothing: no light comes back, and the account shows that it was not served. */
  failed(sourceId: string, from: Aim, now: number, id?: string) {
    const light = this.onItsWay(sourceId, id)
    if (light) light.failed = true
    else if (!this.still) this.nodes.set(from.target, { kind: 'refused', since: now })
  }

  private onItsWay = (sourceId: string, id?: string) =>
    id ? this.lights.find((l) => l.kind === 'request' && l.source === sourceId && l.id === id) : undefined

  private answerWith(sourceId: string, { target, color }: Aim, dots: number, now: number, id?: string) {
    const light = this.onItsWay(sourceId, id)
    if (light) {
      light.answered = Math.min(26, (light.answered ?? 0) + dots)
      return
    }
    this.nodes.delete(target)
    const path = this.wayOf(sourceId, target)
    if (path && !this.still) this.lights.push(...this.dots(sourceId, { target, color }, dots, path.length, now))
  }

  private dots(source: string, { target, color }: Aim, count: number, at: number, now: number): Light[] {
    return Array.from({ length: count }, (_, i) => ({ kind: 'answer', source, target, color, at, from: now + i * DOT_EVERY_MS, size: 1.3 + (i % 3) * 0.35 }))
  }

  /** Only what repeats by itself moves: nothing has just happened. */
  get calm(): boolean {
    return !this.swings.size && this.lights.every((l) => l.kind === 'request' && !l.back && this.repeats(l.source))
  }

  /** When something has to happen next without an event, or null: nothing runs, nothing is drawn. */
  nextWake(now: number): number | null {
    if (this.still) return null
    const times = this.sources.filter((s) => s.repeats && s.state === 'busy').map((s) => this.repeatAt.get(s.id) ?? now)
    return times.length ? Math.max(now, Math.min(...times)) : null
  }

  /** Move everything on by `seconds`; answers whether something still moves. */
  step(now: number, seconds: number): boolean {
    for (const s of this.sources) {
      if (!s.repeats || s.state !== 'busy' || this.still || (this.repeatAt.get(s.id) ?? 0) > now) continue
      this.repeatAt.set(s.id, now + REPEAT_MS)
      this.request(s.id, s, now)
    }
    const added: Light[] = []
    this.lights = this.lights.filter((light) => this.move(light, now, seconds, added))
    this.lights.push(...added)
    for (const [id, swing] of this.swings) if (now - swing.since >= SWING_MS) this.swings.delete(id)
    for (const [key, node] of this.nodes) if (now - node.since > (node.kind === 'waiting' ? WAIT_MS : 700)) this.nodes.delete(key)
    return this.lights.length > 0 || this.swings.size > 0 || this.nodes.size > 0
  }

  private move(light: Light, now: number, seconds: number, added: Light[]): boolean {
    if (light.from > now) return true
    if (light.kind === 'pulse') {
      const path = this.idleWayOf(light.target)
      if (!path) return false
      light.at += PULSE_SPEED * seconds
      if (light.at >= path.length) {
        if (!this.nodes.has(light.target)) this.nodes.set(light.target, { kind: 'arrived', since: now })
        return false
      }
      return true
    }
    const path = this.wayOf(light.source, light.target)
    if (!path) return false
    if (light.kind === 'answer') {
      light.at -= ANSWER_SPEED * seconds
      return light.at > 0
    }
    // A refused request has been at the account when its colour is the one of a refusal.
    const returning = light.back !== undefined && light.color === REFUSED_COLOR
    light.at += (returning ? -1 : 1) * REQUEST_SPEED * seconds
    if (returning && light.at <= path.prism) {
      const { target, color } = light.back!
      added.push({ ...light, target, color, back: undefined, at: path.prism })
      return false
    }
    if (!returning && light.at >= path.length) {
      const over = light.back || light.failed
      this.nodes.set(light.target, { kind: over ? 'refused' : light.answered || this.repeats(light.source) ? 'arrived' : 'waiting', since: now })
      if (light.back) added.push({ ...light, color: REFUSED_COLOR, at: path.length })
      else if (light.answered) added.push(...this.dots(light.source, light, light.answered, path.length, now))
      return false
    }
    return true
  }

  private repeats(id: string): boolean {
    return this.sources.find((s) => s.id === id)?.repeats ?? false
  }
}
