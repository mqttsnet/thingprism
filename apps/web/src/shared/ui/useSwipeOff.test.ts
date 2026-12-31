import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'

import { useSwipeOff } from './useSwipeOff'

const WIDTH = 300
let now = 0

async function card(may = true) {
  const away = vi.fn()
  const pressed = vi.fn()
  const Host = defineComponent({
    setup() {
      const element = ref<HTMLElement | null>(null)
      useSwipeOff(element, { may: () => may, away })
      return () => h('div', { ref: element, onClick: pressed })
    },
  })
  const host = mount(Host, { attachTo: document.body })
  await nextTick()
  const element = host.element as HTMLElement
  Object.defineProperty(element, 'offsetWidth', { value: WIDTH })
  const pointer = (type: string, x: number, y = 0, after = 16) => {
    now += after
    const event = new MouseEvent(type, { bubbles: true, clientX: x, clientY: y, button: 0 })
    Object.assign(event, { pointerId: 1, isPrimary: true })
    ;(type === 'pointerdown' ? element : globalThis).dispatchEvent(event)
  }
  const wheel = (deltaX: number, deltaY = 0, after = 16) => {
    now += after
    const event = new WheelEvent('wheel', { deltaX, deltaY, cancelable: true })
    element.dispatchEvent(event)
    return event.defaultPrevented
  }
  return { host, element, away, pressed, pointer, wheel }
}

describe('putting a card away by hand', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    now += 10_000 // whatever an earlier swipe still holds back is over
    vi.spyOn(performance, 'now').mockImplementation(() => now)
    vi.stubGlobal('DOMMatrixReadOnly', class { m41 = 0 })
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('follows one to one and goes when it was pulled far enough', async () => {
    const { element, away, pointer, pressed } = await card()
    pointer('pointerdown', 0)
    for (const x of [10, 60, 140]) pointer('pointermove', x)
    expect(element.style.transform).toBe('translateX(134px)')
    pointer('pointerup', 140, 0, 500)
    expect(away, 'not before it has left').not.toHaveBeenCalled()
    element.click()
    expect(pressed, 'the end of a drag is no press').not.toHaveBeenCalled()
    vi.runAllTimers()
    expect(away).toHaveBeenCalledTimes(1)
  })

  it('comes back when it was not, and a flick is enough', async () => {
    const slow = await card()
    slow.pointer('pointerdown', 0)
    for (const x of [20, 60]) slow.pointer('pointermove', x)
    slow.pointer('pointerup', 60, 0, 500)
    vi.runAllTimers()
    expect([slow.away.mock.calls.length, slow.element.style.transform]).toEqual([0, ''])

    const quick = await card()
    quick.pointer('pointerdown', 0)
    for (const x of [20, 60]) quick.pointer('pointermove', x)
    quick.pointer('pointerup', 60, 0, 1)
    vi.runAllTimers()
    expect(quick.away).toHaveBeenCalledTimes(1)
  })

  it('leaves a press a press, and scrolling to the list', async () => {
    const { element, pointer, pressed } = await card()
    pointer('pointerdown', 0)
    pointer('pointermove', 3, 2)
    pointer('pointerup', 3)
    element.click()
    expect([pressed.mock.calls.length, element.style.transform]).toEqual([1, ''])
    pointer('pointerdown', 0)
    pointer('pointermove', 4, 30)
    pointer('pointermove', 200, 60)
    expect(element.style.transform).toBe('')
  })

  it('gives way and comes back when it has to be answered', async () => {
    const { element, away, pointer } = await card(false)
    pointer('pointerdown', 0)
    for (const x of [100, 250]) pointer('pointermove', x)
    const pulled = Number(/\((.+)px/.exec(element.style.transform)?.[1])
    expect(pulled).toBeGreaterThan(5)
    expect(pulled).toBeLessThan(60)
    pointer('pointerup', 250, 0, 1)
    vi.runAllTimers()
    expect([away.mock.calls.length, element.style.transform]).toEqual([0, ''])
  })

  it('goes with two fingers, and the rest of that swipe does not take the next one along', async () => {
    const first = await card()
    expect(first.wheel(0, 40), 'down is the list').toBe(false)
    for (let i = 0; i < 6; i++) expect(first.wheel(-30)).toBe(true)
    vi.runAllTimers()
    expect(first.away).toHaveBeenCalledTimes(1)
    const next = await card()
    for (let i = 0; i < 10; i++) next.wheel(-30) // the trackpad runs on
    vi.runAllTimers()
    expect(next.away).not.toHaveBeenCalled()
    for (let i = 0; i < 6; i++) next.wheel(-30, 0, i ? 16 : 1000) // a new swipe
    vi.runAllTimers()
    expect(next.away).toHaveBeenCalledTimes(1)
  })

  it('goes all the same when what it lay in is closed meanwhile', async () => {
    const { host, away, pointer } = await card()
    pointer('pointerdown', 0)
    for (const x of [20, 200]) pointer('pointermove', x)
    pointer('pointerup', 200)
    host.unmount()
    expect(away).toHaveBeenCalledTimes(1)
    vi.runAllTimers()
    expect(away).toHaveBeenCalledTimes(1)
  })
})
