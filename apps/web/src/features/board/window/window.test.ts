import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import type { BoardShape } from '@/shared/native/board'

import type { BoardMessage } from '../content'
import { SAMPLE_GLANCE, SAMPLE_LOOK, sampleContent } from '../sample'
import { GAP, UNIT } from '../surface/layout'
import type { BoardShell } from './shell'
import WindowPage from './WindowPage.vue'

const message = (change: Partial<BoardMessage> = {}): BoardMessage => ({
  content: sampleContent('zh-CN', new Date()),
  look: SAMPLE_LOOK,
  glance: SAMPLE_GLANCE,
  glass: true,
  pinned: false,
  held: false,
  side: { x: 'right', y: 'bottom' },
  ...change,
})

function shellWith(first: BoardMessage | null) {
  let hear: (message: BoardMessage) => void = () => undefined
  const shapes: BoardShape[] = []
  const shell = {
    ready: vi.fn(async () => first),
    onFilled: vi.fn((listener) => ((hear = listener), () => undefined)),
    shape: (shape: BoardShape) => void shapes.push(shape),
    drag: vi.fn(),
    do: vi.fn(),
  } satisfies BoardShell
  return { shell, shapes, tell: (next: BoardMessage) => hear(next) }
}
const settle = async () => {
  await Promise.resolve()
  await nextTick()
  await nextTick()
}

let page: ReturnType<typeof mount> | undefined
afterEach(() => page?.unmount())
async function open(first: BoardMessage | null, part: 'board' | 'glance' = 'board') {
  const told = shellWith(first)
  page = mount(WindowPage, { props: { part, shell: told.shell } })
  await settle()
  return { page, ...told }
}

describe('the window of the board', () => {
  it('says how large it is and where each card lies, by the ID of its item', async () => {
    const { shapes } = await open(message())
    const [shape] = shapes
    expect(shape!.cards.map((c) => c.id)).toEqual(['a', 'b', 'c', 'd'])
    const [left] = [shape!.cards[0]!.x]
    expect(shape!.cards[2]).toMatchObject({ x: left + UNIT + GAP, y: left + UNIT + GAP, w: UNIT, h: UNIT, r: 22 })
    expect(shape!.width).toBe(2 * UNIT + GAP + 2 * left)
  })

  it('scales with the size that was chosen', async () => {
    const { shapes } = await open(message({ look: { ...SAMPLE_LOOK, size: 130 } }))
    expect(shapes[0]!.cards[1]).toMatchObject({ w: UNIT * 1.3, r: 22 * 1.3 })
  })

  it('shows nothing without facts, or with facts of another version', async () => {
    const { page, tell } = await open(message({ content: null }))
    expect(page.text()).toBe('')
    tell(message())
    await settle()
    expect(page.text()).toContain('公司')
    tell(message({ content: { ...sampleContent('zh-CN', new Date()), v: 2 as never } }))
    await settle()
    expect(page.text()).toBe('')
  })

  it('draws no card of its own over the glass of the system', async () => {
    const { page, tell } = await open(message())
    expect(page.find('[data-material="native"]').exists()).toBe(true)
    tell(message({ glass: false }))
    await settle()
    expect(page.find('[data-material="solid"]').exists()).toBe(true)
  })

  it('starts a drag only once the pointer has moved, and then clicks nothing', async () => {
    const { page, shell } = await open(message())
    const card = page.find('[data-item="a"] [role="button"]')
    await card.trigger('pointerdown', { button: 0, clientX: 100, clientY: 100 })
    await card.trigger('pointermove', { buttons: 1, clientX: 102, clientY: 100 })
    expect(shell.drag).not.toHaveBeenCalled()
    await card.trigger('pointermove', { buttons: 1, clientX: 110, clientY: 100 })
    expect(shell.drag).toHaveBeenCalledOnce()
    await card.trigger('click')
    expect(shell.do).not.toHaveBeenCalled()
    await card.trigger('pointerdown', { button: 0, clientX: 100, clientY: 100 })
    await card.trigger('click')
    expect(shell.do).toHaveBeenCalledWith('account:office')
  })

  it('leads from a row to its window', async () => {
    const { page, shell } = await open(message({ look: { ...SAMPLE_LOOK, items: [{ id: 'w', kind: 'work', size: 'm', of: 'auto', draw: 'ring' }] } }))
    await page.findAll('.windows button')[1]!.trigger('click')
    expect(shell.do).toHaveBeenCalledExactlyOnceWith('window:shop')
  })

  it('speaks the language of the facts', async () => {
    const { page } = await open(message({ content: sampleContent('en', new Date()) }))
    expect(page.text()).toContain('Tokens today')
  })
})

describe('the glance', () => {
  it('has its two buttons only while it was clicked', async () => {
    const { page, shell, tell } = await open(message(), 'glance')
    expect(page.findAll('button')).toHaveLength(0)
    tell(message({ pinned: true }))
    await settle()
    const [app, board] = page.findAll('button')
    await app!.trigger('click')
    await board!.trigger('click')
    expect(shell.do.mock.calls).toEqual([['open'], ['off']])
  })

  it('shows the account in use when several are, and one when none is', async () => {
    const { page, tell } = await open(message(), 'glance')
    expect(page.findAll('section')).toHaveLength(2)
    tell(message({ content: { ...sampleContent('zh-CN', new Date()), in_use: [] } }))
    await settle()
    expect(page.findAll('section')).toHaveLength(1)
  })
})
