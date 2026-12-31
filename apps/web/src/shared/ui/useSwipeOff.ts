import { onBeforeUnmount, watch, type Ref } from 'vue'

import { project, releaseVelocity, rubberband, type Sample } from '../motion/gesture'

/** Below this a press is a press: nobody holds quite still. */
const SLACK = 6
/** Past this part of its width a card goes, or when it was thrown that far. */
const FAR = 0.42
const BEYOND = 48
/** Nothing says that two fingers have left the trackpad; this long without a word means it. */
const WHEEL_ENDS = 110

/** After a card has gone, the rest of the same swipe must not take the next one along. */
let wheelRests = 0

interface Options {
  /** Whether it can go. If not it gives way a little, so that one feels why. */
  may: () => boolean
  away: () => void
}

/**
 * Swipe something to the right to put it away, with the pointer, a finger or two fingers on a trackpad. It
 * follows one to one, can be caught while it moves, and goes on with the speed it was let go with.
 */
export function useSwipeOff(element: Readonly<Ref<HTMLElement | null>>, { may, away }: Options): void {
  let offset = 0
  let gone = false
  let release: (() => void) | undefined
  let leaving: ReturnType<typeof setTimeout> | undefined
  /** How far two fingers have pulled, before any resistance. */
  let pull = 0
  let wheelTimer: ReturnType<typeof setTimeout> | undefined
  let samples: Sample[] = []

  const width = () => element.value?.offsetWidth || 1

  function follow(wanted: number) {
    const target = element.value
    if (!target) return
    offset = wanted < 0 || !may() ? rubberband(wanted, width()) * 0.4 : wanted
    samples = [...samples.slice(-7), { at: performance.now(), position: offset }]
    target.style.transition = 'none'
    target.style.transform = `translateX(${offset}px)`
    target.style.opacity = String(1 - Math.max(0, offset - 40) / (width() * 1.2))
  }

  function start() {
    const target = element.value!
    // From where it is on the screen, which may be the middle of its way back.
    offset = new DOMMatrixReadOnly(getComputedStyle(target).transform).m41
    samples = [{ at: performance.now(), position: offset }]
  }

  function settle() {
    const target = element.value
    offset = 0
    if (!target) return
    target.style.transition = 'transform var(--tp-spring-time) var(--tp-spring), opacity 0.2s'
    target.style.transform = ''
    target.style.opacity = ''
  }

  function leave(speed: number) {
    const target = element.value
    if (!target || gone) return
    gone = true
    const way = width() + BEYOND - offset
    const seconds = Math.min(0.3, Math.max(0.12, (1.6 * way) / Math.max(speed, 900)))
    target.style.transition = `transform ${seconds}s cubic-bezier(0.25, 0.6, 0.4, 1), opacity ${seconds}s`
    target.style.transform = `translateX(${width() + BEYOND}px)`
    target.style.opacity = '0'
    leaving = setTimeout(goes, seconds * 1000)
  }

  function goes() {
    leaving = undefined
    away()
  }

  function letGo() {
    const speed = releaseVelocity(samples, performance.now())
    if (may() && offset + project(speed) > width() * FAR) leave(speed)
    else settle()
  }

  function onPointerdown(event: PointerEvent) {
    const target = element.value
    if (!target || gone || event.button !== 0 || !event.isPrimary) return
    release?.()
    const { clientX: x, clientY: y, pointerId } = event
    let base = 0
    let moving = false

    const onMove = (move: PointerEvent) => {
      if (move.pointerId !== pointerId) return
      const [dx, dy] = [move.clientX - x, move.clientY - y]
      if (!moving) {
        if (Math.abs(dx) < SLACK && Math.abs(dy) < SLACK) return
        if (Math.abs(dy) >= Math.abs(dx)) return release?.() // the list scrolls
        moving = true
        start()
        base = offset - Math.sign(dx) * SLACK // no jump over what was waited for
        target.setPointerCapture?.(pointerId)
      }
      follow(base + dx)
    }
    const onUp = (up: PointerEvent) => {
      if (up.pointerId !== pointerId) return
      release?.()
      if (!moving) return
      // The press that ends a drag presses nothing.
      const swallow = (click: Event) => {
        click.stopPropagation()
        click.preventDefault()
      }
      target.addEventListener('click', swallow, { capture: true, once: true })
      setTimeout(() => target.removeEventListener('click', swallow, { capture: true }))
      if (up.type === 'pointercancel') settle()
      else letGo()
    }
    release = () => {
      globalThis.removeEventListener('pointermove', onMove)
      globalThis.removeEventListener('pointerup', onUp)
      globalThis.removeEventListener('pointercancel', onUp)
      release = undefined
    }
    globalThis.addEventListener('pointermove', onMove)
    globalThis.addEventListener('pointerup', onUp)
    globalThis.addEventListener('pointercancel', onUp)
  }

  function onWheel(event: WheelEvent) {
    const sideways = Math.abs(event.deltaX) > Math.abs(event.deltaY) * 1.2
    if (!sideways || event.ctrlKey) return
    event.preventDefault() // or the browser goes back a page
    const now = performance.now()
    if (now < wheelRests) {
      wheelRests = now + WHEEL_ENDS
      return
    }
    if (gone) return
    if (wheelTimer === undefined) {
      start()
      pull = offset
    }
    clearTimeout(wheelTimer)
    follow((pull -= event.deltaX))
    if (may() && offset > width() * FAR) {
      wheelTimer = undefined
      wheelRests = now + 2 * WHEEL_ENDS
      return leave(1200)
    }
    wheelTimer = setTimeout(() => {
      wheelTimer = undefined
      letGo()
    }, WHEEL_ENDS)
  }

  watch(
    element,
    (now, before) => {
      before?.removeEventListener('pointerdown', onPointerdown)
      before?.removeEventListener('wheel', onWheel)
      now?.addEventListener('pointerdown', onPointerdown)
      now?.addEventListener('wheel', onWheel, { passive: false })
    },
    { immediate: true, flush: 'post' },
  )
  onBeforeUnmount(() => {
    release?.()
    clearTimeout(wheelTimer)
    if (leaving === undefined) return
    // What it lay in was closed while it was on its way out: it goes all the same.
    clearTimeout(leaving)
    goes()
  })
}
