import { beforeEach, describe, expect, it } from 'vitest'

import { FlowEngine, REFUSED_COLOR, type FlowSource, type FlowTarget } from './engine'
import { stageOf } from './geometry'

const source = (id: string, target: string, fields: Partial<FlowSource> = {}): FlowSource => ({
  id,
  target,
  state: 'busy',
  color: '#111111',
  tokens: 0,
  repeats: false,
  roams: false,
  ...fields,
})
const A = { target: 'a', color: '#111111' }
const B = { target: 'b', color: '#111111' }
const target = (key: string): FlowTarget => ({ key, color: '#222222', resting: false })

/** Runs it in frames of 1/60 s; answers when it stood still, or null when it still moved. */
function run(engine: FlowEngine, from: number, seconds: number): number | null {
  for (let i = 1; i <= seconds * 60; i++) if (!engine.step(from + (i * 1000) / 60, 1 / 60)) return from + (i * 1000) / 60
  return null
}

describe('the flow', () => {
  let engine: FlowEngine
  beforeEach(() => {
    engine = new FlowEngine()
    engine.layout(stageOf(400, 300), new Map([['w', 40], ['app', 200]]), new Map([['a', 20], ['b', 260]]))
    engine.show([source('w', 'a'), source('app', 'b')], [target('a'), target('b')], 0)
  })

  it('stands still while nothing happens, and needs no waking', () => {
    expect(engine.step(16, 1 / 60)).toBe(false)
    expect(engine.nextWake(0)).toBeNull()
  })

  it('sends one light for a request and lets the account wait for its answer', () => {
    engine.request('app', B, 0)
    expect(run(engine, 0, 2)).toBeNull()
    expect(engine.lights).toHaveLength(0)
    expect(engine.nodes.get('b')?.kind).toBe('waiting')

    engine.answer('app', B, 2400, 2000)
    expect(engine.nodes.has('b')).toBe(false)
    const dots = engine.lights.length
    expect(dots).toBeGreaterThan(8)
    expect(engine.lights.every((l) => l.kind === 'answer')).toBe(true)
    expect(run(engine, 2000, 8)).not.toBeNull()
  })

  it('sends an answer that was faster than its light back once that has arrived, and waits for nothing more', () => {
    engine.request('app', B, 0, 'r1')
    engine.firstOutput('app', B, 50, 'r1')
    engine.answer('app', B, 100, 100, 'r1')
    expect(engine.lights.map((l) => l.kind)).toEqual(['request'])
    const kinds = new Set<string>()
    let rested = false
    for (let i = 7; i < 900 && !rested; i++) {
      rested = !engine.step((i * 1000) / 60, 1 / 60)
      for (const l of engine.lights) kinds.add(l.kind)
      for (const n of engine.nodes.values()) kinds.add(n.kind)
    }
    expect([...kinds]).toEqual(['request', 'answer', 'arrived'])
    expect(rested).toBe(true)
  })

  it('brings nothing back from a request that came to nothing', () => {
    engine.request('app', B, 0, 'r1')
    run(engine, 0, 2)
    engine.failed('app', B, 2000, 'r1')
    expect(engine.lights).toHaveLength(0)
    expect(engine.nodes.get('b')?.kind).toBe('refused')
    expect(run(engine, 2000, 2)).not.toBeNull()
    engine.request('app', B, 5000, 'r2')
    engine.failed('app', B, 5010, 'r2')
    expect(run(engine, 5010, 4)).not.toBeNull()
  })

  it('lets a few dots come back when an answer begins', () => {
    engine.request('app', B, 0)
    run(engine, 0, 2)
    engine.firstOutput('app', B, 2000)
    expect(engine.nodes.has('b')).toBe(false)
    expect(engine.lights.map((l) => l.kind)).toEqual(Array.from({ length: 5 }, () => 'answer'))
  })

  it('sends more dots for more tokens, never a flood', () => {
    engine.answer('w', A, 100, 0)
    const few = engine.lights.length
    engine.lights = []
    engine.answer('w', A, 5_000_000, 0)
    expect(engine.lights.length).toBeGreaterThan(few)
    expect(engine.lights.length).toBeLessThanOrEqual(26)
  })

  it('turns a refused request back to the prism and on to the next account', () => {
    engine.request('w', A, 0)
    engine.rerouted('w', 'a', { target: 'b', color: '#333333' }, 10)
    // Its line leads to the other account now; the light still turns, nothing swings.
    engine.show([source('w', 'b', { color: '#333333', roams: true }), source('app', 'b')], [target('a'), target('b')], 20)
    expect(engine.swings.size).toBe(0)
    const colors = new Set<string>()
    for (let i = 1; i < 300; i++) {
      engine.step((i * 1000) / 60, 1 / 60)
      for (const l of engine.lights) colors.add(`${l.target} ${l.color}`)
    }
    expect([...colors]).toEqual(['a #111111', `a ${REFUSED_COLOR}`, 'b #333333'])
    expect(engine.nodes.get('b')?.kind).toBe('waiting')
  })

  it('turns back from the account when the request had already arrived there', () => {
    engine.request('w', A, 0)
    run(engine, 0, 2)
    expect(engine.nodes.get('a')?.kind).toBe('waiting')
    engine.rerouted('w', 'a', { target: 'b', color: '#333333' }, 2000)
    expect(engine.nodes.get('a')?.kind).toBe('refused')
    expect(engine.lights).toMatchObject([{ target: 'a', color: REFUSED_COLOR, back: { target: 'b' } }])
  })

  it('lets two requests of one application go to two accounts at the same time', () => {
    engine.request('app', B, 0)
    engine.show([source('app', 'a', { roams: true })], [target('a'), target('b')], 5)
    engine.request('app', A, 5)
    expect(engine.lights.map((l) => l.target)).toEqual(['b', 'a'])
    expect(engine.swings.size).toBe(0)
    engine.answer('app', B, 100, 2000)
    expect(engine.lights.filter((l) => l.kind === 'answer').every((l) => l.target === 'b')).toBe(true)
  })

  it('swings over when a window gets another account, and forgets its old light', () => {
    engine.request('w', A, 0)
    engine.show([source('w', 'b', { color: '#444444' }), source('app', 'b')], [target('a'), target('b')], 100)
    expect(engine.lights).toHaveLength(0)
    expect(engine.swings.get('w')).toMatchObject({ y: 20, color: '#111111' })
    expect(run(engine, 100, 2)).not.toBeNull()
    expect(engine.swings.size).toBe(0)
  })

  it('repeats a calm light for a window at work, and only for that', () => {
    engine.show([source('w', 'a', { repeats: true }), source('app', 'b')], [target('a'), target('b')], 0)
    expect(engine.nextWake(0)).toBe(0)
    engine.step(16, 1 / 60)
    expect(engine.lights.map((l) => l.source)).toEqual(['w'])
    expect(engine.nextWake(20)).toBeGreaterThan(2000)
    expect(engine.calm).toBe(true)
    engine.answer('w', A, 100, 20)
    expect(engine.calm).toBe(false)
    engine.show([source('w', 'a', { repeats: true, state: 'waiting' })], [target('a')], 50)
    expect(engine.nextWake(50)).toBeNull()
  })

  it('moves nothing when motion is not wanted', () => {
    engine.still = true
    engine.request('w', A, 0)
    engine.answer('w', A, 500, 0)
    engine.show([source('w', 'b', { repeats: true })], [target('a'), target('b')], 10)
    expect(engine.lights).toHaveLength(0)
    expect(engine.swings.size).toBe(0)
    expect(engine.nextWake(0)).toBeNull()
  })

  it('drops the light of a source that is gone', () => {
    engine.request('w', A, 0)
    engine.show([source('app', 'b')], [target('b')], 10)
    expect(engine.lights).toHaveLength(0)
  })

  it('pulses refracted light across ready targets and scales prism glow with activity', () => {
    expect(engine.glowOpacity).toBe(0.16)
    engine.show([], [target('a'), { key: 'b', color: '#222222', resting: true }], 0)
    engine.pulse(100)
    expect(engine.lights).toHaveLength(1)
    expect(engine.lights[0]).toMatchObject({ kind: 'pulse', target: 'a' })
    expect(engine.glowOpacity).toBeGreaterThan(0.3)
    expect(run(engine, 100, 3)).not.toBeNull()
    expect(engine.lights).toHaveLength(0)
    expect(engine.glowOpacity).toBe(0.16)
  })
})
