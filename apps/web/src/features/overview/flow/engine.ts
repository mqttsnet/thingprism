import { FLOW } from '@/app/theme'

import type { Stage, Way } from './geometry'
import { way } from './geometry'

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
}

export interface FlowTarget {
  key: string
  color: string
  /** Cannot be used now: a broken, pale line. */
  resting: boolean
}

export interface Light {
  kind: 'request' | 'answer'
  source: string
  target: string
  color: string
  /** How far along its way, in px. */
  at: number
  /** Not before this moment (the dots of an answer follow each other). */
  from: number
  /** A request that was refused: back to the prism, then on to another account. */
  back?: { target: string; color: string }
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
const DOT_EVERY_MS = 95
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
  private turned = new Set<string>()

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
      if (!was || was.target === source.target || this.turned.has(source.id)) continue
      this.lights = this.lights.filter((l) => l.source !== source.id)
      const old = this.targetPlace.get(was.target)
      if (old && !this.still) this.swings.set(source.id, { y: old.y, color: was.color, since: now })
    }
    this.turned.clear()
    const ids = new Set(sources.map((s) => s.id))
    this.lights = this.lights.filter((l) => ids.has(l.source))
    for (const id of this.repeatAt.keys()) if (!ids.has(id)) this.repeatAt.delete(id)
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

  /** A request went out. */
  request(sourceId: string, now: number) {
    const source = this.sources.find((s) => s.id === sourceId)
    if (!source || this.still) return
    this.lights.push({ kind: 'request', source: source.id, target: source.target, color: source.color, at: 0, from: now, size: 2 })
  }

  /** The account did not take it: its light turns back to the prism and goes on to this one. */
  rerouted(sourceId: string, to: { target: string; color: string }, now: number) {
    const source = this.sources.find((s) => s.id === sourceId)
    if (!source || this.still || source.target === to.target) return
    // Its line leads there from now on; that is this light's doing, not a change of account.
    this.turned.add(sourceId)
    const light = this.lights.filter((l) => l.source === sourceId && l.kind === 'request' && !l.back).at(-1)
    if (light) {
      light.back = to
      return
    }
    const path = this.wayOf(sourceId, source.target)
    if (!path) return
    this.nodes.set(source.target, { kind: 'refused', since: now })
    this.lights.push({ kind: 'request', source: sourceId, target: source.target, color: REFUSED_COLOR, at: path.length, from: now, back: to, size: 2 })
  }

  /** The answer begins: its account need not be waited for any more. */
  firstOutput(sourceId: string, now: number) {
    const source = this.sources.find((s) => s.id === sourceId)
    if (source) this.answerWith(source, FIRST_DOTS, now)
  }

  /** An answer is complete: more tokens, more dots. */
  answer(sourceId: string, tokens: number, now: number) {
    const source = this.sources.find((s) => s.id === sourceId)
    if (source) this.answerWith(source, Math.min(26, 8 + Math.round(Math.sqrt(Math.max(0, tokens)) / 6)), now)
  }

  private answerWith(source: FlowSource, dots: number, now: number) {
    this.nodes.delete(source.target)
    const path = this.wayOf(source.id, source.target)
    if (!path || this.still) return
    for (let i = 0; i < dots; i++) {
      const size = 1.3 + (i % 3) * 0.35
      this.lights.push({ kind: 'answer', source: source.id, target: source.target, color: source.color, at: path.length, from: now + i * DOT_EVERY_MS, size })
    }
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
      this.request(s.id, now)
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
      this.nodes.set(light.target, { kind: light.back ? 'refused' : this.repeats(light.source) ? 'arrived' : 'waiting', since: now })
      if (light.back) added.push({ ...light, color: REFUSED_COLOR, at: path.length })
      return false
    }
    return true
  }

  private repeats(id: string): boolean {
    return this.sources.find((s) => s.id === id)?.repeats ?? false
  }
}
