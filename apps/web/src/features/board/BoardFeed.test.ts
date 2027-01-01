import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, shallowRef } from 'vue'

import type { BoardAbilities, BoardDeed } from '@/shared/native/board'

import BoardFeed from './BoardFeed'
import type { FreshContent } from './facts'
import { sampleContent } from './sample'
import { useBoard } from './store'

const facts = shallowRef<FreshContent | null>(null)
const seen = vi.hoisted(() => ({ wanted: (() => false) as () => boolean, deeds: [] as string[] }))
vi.mock('./useBoardFacts', () => ({
  useBoardFacts: ({ wanted }: { wanted: () => boolean }) => {
    seen.wanted = wanted
    return facts
  },
}))
vi.mock('./useBoardDeeds', () => ({ useBoardDeeds: () => (what: BoardDeed) => void seen.deeds.push(what) }))

const invoke = vi.fn<(command: string, args?: Record<string, unknown>) => Promise<unknown>>(async () => undefined)
const fills = () => invoke.mock.calls.filter(([command]) => command === 'board_fill').map(([, args]) => args as { content: string; look: { on: boolean; still: boolean }; glance: { percent: number | null } })
const ALL: BoardAbilities = { board: true, glance: true, glass: true, widgets: false, click_through: true, beside: true }

let feed: ReturnType<typeof mount> | undefined
beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  setActivePinia(createPinia())
  facts.value = null
  seen.deeds = []
  invoke.mockClear()
  ;(globalThis as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = { invoke }
})
afterEach(() => {
  feed?.unmount()
  delete (globalThis as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__
  vi.useRealTimers()
})
const open = (abilities: Partial<BoardAbilities> = {}) => (feed = mount(BoardFeed, { props: { workspaceId: 'w1', abilities: { ...ALL, ...abilities } } }))
const settle = async () => {
  await nextTick()
  vi.advanceTimersByTime(200)
}

describe('filling the board on the desktop', () => {
  it('leaves what is there until the facts are here', async () => {
    open()
    await settle()
    expect(fills()).toEqual([])
    facts.value = sampleContent('zh-CN', new Date())
    await settle()
    expect(fills()).toHaveLength(1)
    expect(JSON.parse(fills()[0]!.content)).toMatchObject({ v: 1, in_use: ['office', 'main'] })
    expect(fills()[0]!.glance.percent).toBe(81)
  })

  it('tells of changes made together once, and nothing when nothing changed', async () => {
    open()
    facts.value = sampleContent('zh-CN', new Date())
    await settle()
    const board = useBoard()
    for (const size of [105, 110, 115]) board.set('size', size)
    board.set('on', true)
    await settle()
    expect(fills()).toHaveLength(2)
    expect(fills()[1]!.look).toMatchObject({ on: true, size: 115 })
    facts.value = { ...facts.value }
    await settle()
    expect(fills()).toHaveLength(2)
  })

  it('says every ten minutes that it is still so, with the time it is then', async () => {
    open()
    vi.advanceTimersByTime(11 * 60_000)
    expect(fills()).toEqual([]) // nothing is known yet
    facts.value = sampleContent('zh-CN', new Date())
    await settle()
    const [first] = fills()
    vi.advanceTimersByTime(10 * 60_000)
    expect(fills()).toHaveLength(2)
    expect(Date.parse(JSON.parse(fills()[1]!.content).at) - Date.parse(JSON.parse(first!.content).at)).toBeGreaterThan(8 * 60_000)
    feed!.unmount()
    feed = undefined
    const count = fills().length
    vi.advanceTimersByTime(30 * 60_000)
    expect(fills()).toHaveLength(count)
  })

  it('takes everything away when nobody is signed in any more, or the workspace is another', async () => {
    open()
    facts.value = sampleContent('zh-CN', new Date())
    await settle()
    await feed!.setProps({ workspaceId: 'w2' })
    expect(fills().at(-1)!.content).toBe('')
    await settle()
    feed!.unmount()
    feed = undefined
    expect(fills().at(-1)!.content).toBe('')
  })

  it('asks for facts only when something shows them', () => {
    open()
    const board = useBoard()
    expect(seen.wanted()).toBe(true)
    board.setGlance('hover', false)
    board.setGlance('beside', 'none')
    expect(seen.wanted()).toBe(false)
    board.set('on', true)
    expect(seen.wanted()).toBe(true)
  })

  it('fills the widgets of the system also when the board is off', () => {
    open({ widgets: true })
    useBoard().setGlance('hover', false)
    useBoard().setGlance('beside', 'none')
    expect(seen.wanted()).toBe(true)
  })

  it('passes on what was pressed, and only words', () => {
    open()
    for (const detail of [{ what: 'fold' }, { what: 7 }, null]) globalThis.dispatchEvent(new CustomEvent('thingprism:board', { detail }))
    expect(seen.deeds).toEqual(['fold'])
  })
})
