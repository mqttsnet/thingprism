import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { usePreferences } from '@/app/preferences'

import { DEFAULTS, nextId, readChoices, writeChoices } from './choices'
import { MOST_ITEMS } from './content'
import { targetOf } from './deeds'
import { placeIn, placeOf, readPlace } from './place'
import { useBoard } from './store'

describe('what was chosen', () => {
  it('comes back as it was saved', () => {
    const chosen = { ...DEFAULTS, look: { ...DEFAULTS.look, on: true, columns: 3 as const, clear: 20 } }
    expect(readChoices(writeChoices(chosen))).toEqual(chosen)
  })

  it('is as it came where something is missing, unknown or out of range', () => {
    const saved = { v: 1, look: { on: true, shape: 'star', size: 900, clear: -4, columns: 7, items: [{ id: '1', kind: 'quota', size: 'l', of: 5 }, { id: '1', kind: 'tokens' }, { id: '2', kind: 'weather' }, null] } }
    const { look, glance } = readChoices(JSON.stringify(saved))!
    expect(look).toMatchObject({ on: true, shape: 'board', size: 130, clear: 0, columns: 2 })
    expect(look.items).toEqual([{ id: '1', kind: 'quota', size: 's', of: 'auto', draw: 'ring' }])
    expect(glance).toEqual(DEFAULTS.glance)
  })

  it('may be a board without a card', () => {
    expect(readChoices(JSON.stringify({ v: 1, look: { items: [] } }))!.look.items).toEqual([])
  })

  it('is nothing when nothing readable was saved', () => {
    for (const saved of ['', '{', '[]', 'null', '{"v":9}']) expect(readChoices(saved)).toBeNull()
  })

  it('gives a new card an ID that is free', () => {
    expect(nextId([])).toBe('1')
    expect(nextId(DEFAULTS.look.items)).toBe('5')
  })
})

describe('the board', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })
  const kinds = () => useBoard().items.map((item) => item.kind)

  it('is off until somebody turns it on', () => {
    expect(useBoard().look.on).toBe(false)
  })

  it('keeps every change on this computer', async () => {
    const board = useBoard()
    board.set('on', true)
    board.add('pool')
    board.setGlance('beside', 'none')
    await Promise.resolve()
    setActivePinia(createPinia())
    expect(useBoard().look.on).toBe(true)
    expect(kinds()).toEqual(['quota', 'tokens', 'work', 'many', 'pool'])
    expect(useBoard().glance.beside).toBe('none')
  })

  it('moves, changes and removes a card, and puts it back', () => {
    const board = useBoard()
    board.move('3', 0)
    expect(kinds()).toEqual(['work', 'quota', 'tokens', 'many'])
    board.change('1', { size: 's', draw: 'bar' })
    expect(board.items[1]).toMatchObject({ kind: 'quota', size: 's', draw: 'bar' })
    const back = board.remove('1')
    expect(kinds()).toEqual(['work', 'tokens', 'many'])
    back()
    expect(kinds()).toEqual(['work', 'quota', 'tokens', 'many'])
  })

  it('takes no more than it can show', () => {
    const board = useBoard()
    while (board.items.length < MOST_ITEMS) board.add('tokens')
    expect(board.add('tokens')).toBeNull()
    expect(board.items).toHaveLength(MOST_ITEMS)
  })
})

describe('the strip there was before', () => {
  const had = (values: Record<string, unknown>) => Object.entries(values).forEach(([key, value]) => localStorage.setItem(`thingprism.floating-metrics${key}`, JSON.stringify(value)))
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })
  const now = () => ({ look: useBoard().look, kinds: useBoard().items.map((item) => item.kind), place: readPlace(usePreferences().boardPlace) })

  it('becomes a board with the same figures at the same corner', async () => {
    had({ '-enabled': true, '-corner': 'tl', '': 'proxies,usable,minute,requests' })
    expect(now()).toMatchObject({ look: { on: true, shape: 'board' }, kinds: ['proxy', 'many', 'gate'], place: { x: 'left', y: 'top' } })
    await Promise.resolve()
    setActivePinia(createPinia())
    expect(now()).toMatchObject({ look: { on: true }, kinds: ['proxy', 'many', 'gate'] })
    expect(Object.keys(localStorage).filter((key) => key.includes('floating'))).toEqual([])
  })

  it('becomes a pill when it was folded, with its usual figures when none were chosen', () => {
    had({ '-enabled': true, '-collapsed': true })
    expect(now()).toMatchObject({ look: { on: true, shape: 'pill' }, kinds: ['many', 'pool', 'tokens'], place: { x: 'right', y: 'bottom' } })
  })

  it('stays off when it was off, whatever had been chosen', () => {
    had({ '-enabled': false, '': 'tokens', '-corner': 'tr' })
    expect(now()).toMatchObject({ look: { on: false }, kinds: ['quota', 'tokens', 'work', 'many'], place: null })
  })

  it('does not undo what was chosen since', () => {
    localStorage.setItem('thingprism.board', JSON.stringify(writeChoices(DEFAULTS)))
    had({ '-enabled': true })
    expect(now().look.on).toBe(false)
  })

  it('does not stumble over what cannot be read', () => {
    localStorage.setItem('thingprism.floating-metrics-enabled', '{')
    expect(now().look.on).toBe(false)
    setActivePinia(createPinia())
    had({ '-enabled': true, '': 'weather', '-corner': 7 })
    expect(now().kinds).toEqual(['many', 'pool', 'tokens'])
  })
})

describe('what was pressed', () => {
  it('is known by its name, and a page by the name links have for it', () => {
    expect(targetOf('fold')).toEqual({ kind: 'fold' })
    expect(targetOf('window:w1')).toEqual({ kind: 'window', id: 'w1' })
    expect(targetOf('page:work')).toEqual({ kind: 'page', route: 'instances' })
    expect(targetOf('open')).toBeNull()
    expect(targetOf('page:constructor')).toBeNull()
    expect(targetOf('format:c' as never)).toBeNull()
  })
})

describe('where it lies on a page', () => {
  it('stays at its corner in a window of another size', () => {
    const size = { width: 100, height: 50 }
    const place = placeOf({ x: 880, y: 14 }, { x: 'right', y: 'top' }, size, { width: 1000, height: 800 })
    expect(place).toEqual({ x: 'right', y: 'top', dx: 20, dy: 14 })
    expect(placeIn(readPlace(JSON.stringify(place)), size, { width: 1400, height: 600 })).toEqual({ x: 1280, y: 14 })
  })

  it('is nowhere yet when nothing readable was saved', () => {
    for (const saved of ['', '{}', '{"x":"middle","y":"top","dx":1,"dy":1}']) expect(readPlace(saved)).toBeNull()
  })
})
