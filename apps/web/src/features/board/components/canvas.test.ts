import { mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

import { useLook } from '@/app/look'

import { newItem } from '../choices'
import { sampleContent } from '../sample'
import { useBoard } from '../store'
import { GAP, UNIT } from '../surface/layout'
import BoardCanvas from './BoardCanvas.vue'

/** jsdom lays nothing out: the canvas is 600 wide at the upper left, and a card where the board would put it. */
const WIDTH = 600
const STEP = UNIT + GAP
const LEFT = (WIDTH - (2 * UNIT + GAP)) / 2
const TOP = 24

beforeEach(() => {
  localStorage.clear()
  setActivePinia(createPinia())
  useLook().set('motion', 'less')
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    return (this.classList.contains('canvas') ? { left: 0, top: 0, right: WIDTH, bottom: 500, width: WIDTH, height: 500 } : { left: LEFT, top: TOP, right: LEFT + UNIT, bottom: TOP + UNIT, width: UNIT, height: UNIT }) as DOMRect
  })
})
afterEach(() => {
  canvas?.unmount()
  vi.restoreAllMocks()
})

let canvas: VueWrapper | undefined
function open() {
  const select = (id: string | null) => void canvas?.setProps({ selected: id } as object)
  canvas = mount(BoardCanvas, { props: { content: sampleContent('zh-CN', new Date()), dark: false, selected: null, 'onUpdate:selected': select }, attachTo: document.body }) as VueWrapper
}
const order = () => useBoard().items.map((item) => item.id).join('')
const handle = (id: string) => canvas!.find(`[data-item="${id}"] .handle`)
const event = (name: string, x: number, y: number) => new PointerEvent(name, { clientX: x, clientY: y, pointerId: 1, button: 0, bubbles: true })
const point = (name: string, x: number, y: number) => globalThis.dispatchEvent(event(name, x, y))
const press = (id: string, x: number, y: number) => handle(id).element.dispatchEvent(event('pointerdown', x, y))
const small = () => useBoard().set('items', ['1', '2', '3'].map((id) => newItem(id, 'tokens')))

describe('with the keyboard', () => {
  it('moves a card, removes it, and opens what is about it', async () => {
    open()
    await handle('2').trigger('keydown', { key: 'ArrowRight' })
    expect(order()).toBe('1324')
    await handle('1').trigger('keydown', { key: 'ArrowUp' })
    expect(order()).toBe('1324')
    await handle('3').trigger('keydown', { key: 'Enter' })
    expect(canvas!.emitted('open')).toHaveLength(1)
    expect(handle('3').attributes('aria-pressed')).toBe('true')
    await handle('3').trigger('keydown', { key: 'Delete' })
    expect(canvas!.emitted('remove')).toEqual([['3']])
  })

  it('says where a card is now, and what the keys do', async () => {
    open()
    await handle('2').trigger('keydown', { key: 'ArrowRight' })
    expect(canvas!.emitted('say')).toEqual([['今日 Tokens，第 3 个，共 4 个']])
    expect(handle('2').attributes('aria-label')).toBe('今日 Tokens，小，第 3 个')
    expect(document.getElementById(handle('2').attributes('aria-describedby')!)?.textContent).toContain('方向键')
  })
})

describe('with the pointer', () => {
  it('chooses a card that is only pressed', async () => {
    open()
    small()
    await nextTick()
    press('1', LEFT + 20, TOP + 20)
    point('pointermove', LEFT + 23, TOP + 20)
    point('pointerup', LEFT + 23, TOP + 20)
    await nextTick()
    expect(handle('1').attributes('aria-pressed')).toBe('true')
    expect(order()).toBe('123')
  })

  it('makes room where a card is held, and leaves it there', async () => {
    open()
    small()
    await nextTick()
    press('1', LEFT + 20, TOP + 20)
    point('pointermove', LEFT + 20 + STEP, TOP + 20)
    await nextTick()
    expect(order()).toBe('213')
    expect(document.querySelector('.ghost')).not.toBeNull()
    point('pointermove', LEFT + 20, TOP + 20 + STEP)
    expect(order()).toBe('231')
    point('pointerup', LEFT + 20, TOP + 20 + STEP)
    await nextTick()
    expect(order()).toBe('231')
    expect(document.querySelector('.ghost')).toBeNull()
  })

  it('puts it back when the drag is given up', async () => {
    open()
    small()
    await nextTick()
    press('1', LEFT + 20, TOP + 20)
    point('pointermove', LEFT + 20 + STEP, TOP + 20)
    expect(order()).toBe('213')
    globalThis.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await nextTick()
    expect(order()).toBe('123')
    expect(document.querySelector('.ghost')).toBeNull()
  })

  it('takes a new card in while it is over the board, and out again beside it', async () => {
    open()
    small()
    await nextTick()
    const pressed = vi.fn()
    const from = document.createElement('div')
    const { take } = canvas!.vm as unknown as { take: (event: Event, item: () => unknown, from: HTMLElement, press: () => void) => void }
    take(event('pointerdown', 10, 700), () => newItem('9', 'pool'), from, pressed)
    point('pointermove', 100, 690)
    expect(order()).toBe('123')
    point('pointermove', LEFT + 20, TOP + 20)
    expect(order()).toContain('9')
    point('pointermove', 100, 690)
    expect(order()).toBe('123')
    point('pointerup', 100, 690)
    expect(order()).toBe('123')
    expect(pressed).not.toHaveBeenCalled()
  })
})
