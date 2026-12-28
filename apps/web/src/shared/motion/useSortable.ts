import { onScopeDispose, ref, shallowRef } from 'vue'

import { resist, sortPosition, type Box } from './gesture'

/**
 * Sorting a list by dragging a row at its handle. The row follows the pointer, the others make room,
 * and `onMove` gets where it was let go. Rows are the children of `list` marked with `data-sort`.
 * The same with the keyboard: arrow keys on the handle.
 */
export function useSortable(list: () => HTMLElement | null, onMove: (from: number, to: number) => void) {
  /** The row in the hand, how far it is from its place, and how the others make room. */
  const dragging = ref<number | null>(null)
  const offset = ref(0)
  const shifts = shallowRef<readonly number[]>([])
  let stop: (() => void) | undefined

  const rows = () => [...(list()?.querySelectorAll<HTMLElement>('[data-sort]') ?? [])]

  function onPointerDown(event: PointerEvent, from: number) {
    if (event.button !== 0 || dragging.value !== null) return
    const boxes: Box[] = rows().map((row) => ({ top: row.offsetTop, height: row.offsetHeight }))
    const own = boxes[from]
    const last = boxes.at(-1)
    if (!own || !last) return
    event.preventDefault()
    const handle = event.currentTarget as HTMLElement
    handle.setPointerCapture(event.pointerId)
    const start = event.clientY
    const highest = boxes[0]!.top - own.top
    const lowest = last.top + last.height - own.top - own.height
    let to = from
    dragging.value = from
    offset.value = 0
    shifts.value = boxes.map(() => 0)

    const move = (e: PointerEvent) => {
      offset.value = resist(e.clientY - start, highest, lowest, own.height)
      const place = sortPosition(boxes, from, offset.value)
      to = place.to
      shifts.value = place.shifts.map((s) => s * own.height)
    }
    const end = (e: Event) => {
      stop?.()
      if (e.type === 'pointerup' && to !== from) onMove(from, to)
    }
    const cancel = (e: KeyboardEvent) => e.key === 'Escape' && (e.stopPropagation(), stop?.())
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', end)
    handle.addEventListener('pointercancel', end)
    globalThis.addEventListener('keydown', cancel, true)
    stop = () => {
      stop = undefined
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', end)
      handle.removeEventListener('pointercancel', end)
      globalThis.removeEventListener('keydown', cancel, true)
      dragging.value = null
      offset.value = 0
      shifts.value = []
    }
  }

  function onKeyDown(event: KeyboardEvent, from: number) {
    const step = { ArrowUp: -1, ArrowDown: 1 }[event.key]
    if (!step) return
    event.preventDefault()
    const to = from + step
    if (to < 0 || to >= rows().length) return
    onMove(from, to)
    keepFocus(event.currentTarget as HTMLElement)
  }

  /** A row that is put elsewhere in the page loses the focus: it comes back, unless somebody has gone on. */
  function keepFocus(handle: HTMLElement) {
    let frames = 60
    const look = () => {
      const at = document.activeElement
      if (!handle.isConnected || (at !== handle && at !== document.body)) return
      if (at !== handle) handle.focus({ preventScroll: true })
      if (--frames) requestAnimationFrame(look)
    }
    requestAnimationFrame(look)
  }

  /** The style of a row while something is dragged. */
  function rowStyle(index: number) {
    if (dragging.value === null) return undefined
    const y = index === dragging.value ? offset.value : (shifts.value[index] ?? 0)
    return { transform: `translateY(${y}px)` }
  }

  onScopeDispose(() => stop?.())
  return { dragging, rowStyle, onPointerDown, onKeyDown }
}
