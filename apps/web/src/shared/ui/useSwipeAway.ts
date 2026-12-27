import { onBeforeUnmount, type Ref } from 'vue'

import { project, releaseVelocity, rubberband, type Sample } from '../motion/gesture'

/**
 * Drag a panel by its handle towards the right edge to put it away: it follows the pointer, a flick
 * is enough, and it can be caught again while it moves. Buttons on the handle keep working.
 */
export function useSwipeAway(panel: Readonly<Ref<HTMLElement | null>>, dismiss: () => void) {
  let stop: (() => void) | undefined

  function onPointerdown(event: PointerEvent) {
    const target = panel.value
    if (!target || event.button !== 0 || (event.target as Element).closest('button, a, input')) return
    const handle = event.currentTarget as HTMLElement
    // Start from where the panel is on screen, which may be the middle of its own transition.
    const base = new DOMMatrixReadOnly(getComputedStyle(target).transform).m41
    const startX = event.clientX
    let samples: Sample[] = [{ at: performance.now(), position: startX }]
    let offset = base
    handle.setPointerCapture(event.pointerId)
    target.style.transition = 'none'

    const onMove = (move: PointerEvent) => {
      samples = [...samples.slice(-7), { at: performance.now(), position: move.clientX }]
      const wanted = base + move.clientX - startX
      offset = wanted < 0 ? rubberband(wanted, target.offsetWidth) * 0.5 : wanted
      target.style.transform = `translateX(${offset}px)`
    }
    const onUp = () => {
      stop?.()
      const end = offset + project(releaseVelocity(samples, performance.now()))
      target.style.transition = ''
      target.style.transform = ''
      if (end > target.offsetWidth / 2) dismiss()
    }
    stop = () => {
      handle.removeEventListener('pointermove', onMove)
      handle.removeEventListener('pointerup', onUp)
      handle.removeEventListener('pointercancel', onUp)
      stop = undefined
    }
    handle.addEventListener('pointermove', onMove)
    handle.addEventListener('pointerup', onUp)
    handle.addEventListener('pointercancel', onUp)
  }

  onBeforeUnmount(() => stop?.())
  return { onPointerdown }
}
