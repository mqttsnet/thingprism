import { onBeforeUnmount, ref, watch, type Ref } from 'vue'

/** Long enough for the longest closing transition; a spring looks settled well before its end. */
const LEAVE_MS = 420

/**
 * Something that opens and closes along the same path, and may change its mind halfway: `mounted`
 * keeps the element in the page until it has left, `shown` drives its transition. Opening again while
 * it leaves turns it round from where it is, because the element was never replaced.
 */
export function usePresence(open: Readonly<Ref<boolean>>): { mounted: Ref<boolean>; shown: Ref<boolean> } {
  const mounted = ref(open.value)
  const shown = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  let frame = 0

  function enter() {
    clearTimeout(timer)
    mounted.value = true
    // Two frames: the closed state has to be painted before the open one, or nothing moves.
    frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => (shown.value = true))
    })
  }

  function leave() {
    cancelAnimationFrame(frame)
    shown.value = false
    clearTimeout(timer)
    timer = setTimeout(() => (mounted.value = false), LEAVE_MS)
  }

  watch(open, (is) => (is ? enter() : leave()))
  if (open.value) enter()
  onBeforeUnmount(() => {
    clearTimeout(timer)
    cancelAnimationFrame(frame)
  })
  return { mounted, shown }
}
