import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

import { project, releaseVelocity, resist } from '@/shared/motion/gesture'
import { createSpring, followPointer } from '@/shared/motion/spring'

import type { BoardSide } from '../content'

/** Free space at the edges of the screen, and how near to one it is drawn to it. */
export const EDGE = 14
export const DRAW = 70
/** Faster than this it was thrown, and may swing a little as it lands. */
const THROWN = 300
const FAR = 200

export interface Bounds {
  left: number
  top: number
  right: number
  bottom: number
}

/** Where something thrown from `at` comes to rest: as far as its speed takes it, inside, and at an edge that is near. */
export function landing(at: { x: number; y: number }, speed: { x: number; y: number }, bounds: Bounds): { x: number; y: number } {
  const rest = (value: number, by: number, from: number, to: number) => {
    const end = Math.min(Math.max(value + project(by), from), Math.max(from, to))
    if (end - from < DRAW) return from
    return to - end < DRAW ? to : end
  }
  return { x: rest(at.x, speed.x, bounds.left, bounds.right), y: rest(at.y, speed.y, bounds.top, bounds.bottom) }
}

/**
 * Moves the board on a page the way the desktop app moves its window: with the pointer, on with its speed when let
 * go, and to an edge that is near. It can be caught in flight.
 */
export function useGlide(options: {
  /** Of the board, and the room there is for it; `top` is taken by a bar. */
  size: () => { width: number; height: number }
  room: () => { width: number; height: number; top?: number; bottom?: number; left?: number }
  still: () => boolean
  start: () => { x: number; y: number } | null
  /** It came to rest at the hand of somebody. */
  onRest?: (at: { x: number; y: number; side: BoardSide }) => void
}) {
  const at = reactive({ x: 0, y: 0 })
  const side = reactive<BoardSide>({ x: 'right', y: 'bottom' })
  const held = ref(false)
  const spring = createSpring({ x: 0, y: 0 }, ({ x, y }) => Object.assign(at, { x, y }), options.still)
  let release: (() => void) | undefined
  let placed = false

  const bounds = (): Bounds => {
    const { width, height } = options.size()
    const { width: w, height: h, top = 0, bottom = 0, left = 0 } = options.room()
    const [l, t] = [EDGE + left, EDGE + top]
    return { left: l, top: t, right: Math.max(l, w - width - EDGE), bottom: Math.max(t, h - height - EDGE - bottom) }
  }
  const inside = ({ x, y }: { x: number; y: number }) => {
    const b = bounds()
    return { x: Math.min(Math.max(x, b.left), b.right), y: Math.min(Math.max(y, b.top), b.bottom) }
  }
  function hang() {
    const { width, height } = options.size()
    const room = options.room()
    side.x = at.x + width / 2 > room.width / 2 ? 'right' : 'left'
    side.y = at.y + height / 2 > room.height / 2 ? 'bottom' : 'top'
  }

  function grab(event: PointerEvent, on: HTMLElement) {
    if (release) return
    const [dx, dy] = [event.clientX - at.x, event.clientY - at.y]
    const pointer = followPointer()
    pointer.add(event)
    spring.stop()
    held.value = true
    on.setPointerCapture?.(event.pointerId)

    const move = (e: PointerEvent) => {
      if (e.pointerId !== event.pointerId) return
      pointer.add(e)
      const b = bounds()
      spring.set({ x: resist(e.clientX - dx, b.left, b.right, FAR), y: resist(e.clientY - dy, b.top, b.bottom, FAR) })
    }
    const end = (e: PointerEvent) => {
      if (e.pointerId !== event.pointerId) return
      release?.()
      const speed = { x: releaseVelocity(pointer.samples('x'), e.timeStamp), y: releaseVelocity(pointer.samples('y'), e.timeStamp) }
      const target = landing(at, speed, bounds())
      spring.to(target, {
        speed,
        damping: Math.hypot(speed.x, speed.y) > THROWN ? 0.82 : 1,
        rest: () => {
          hang()
          options.onRest?.({ ...target, side: { ...side } })
        },
      })
    }
    on.addEventListener('pointermove', move)
    on.addEventListener('pointerup', end)
    on.addEventListener('pointercancel', end)
    release = () => {
      release = undefined
      held.value = false
      on.removeEventListener('pointermove', move)
      on.removeEventListener('pointerup', end)
      on.removeEventListener('pointercancel', end)
    }
  }

  /** The first place, once its size is known; from then on it keeps its corner when it gets larger or smaller. */
  watch(
    () => ({ ...options.size() }),
    (size, before) => {
      if (!size.width || !size.height) return
      if (!placed) {
        placed = true
        const b = bounds()
        spring.set(inside(options.start() ?? { x: b.right, y: b.bottom }))
        hang()
      } else if (before && !held.value) {
        const x = side.x === 'right' ? at.x + before.width - size.width : at.x
        const y = side.y === 'bottom' ? at.y + before.height - size.height : at.y
        spring.set({ x, y })
        spring.to(inside({ x, y }))
      }
    },
    { immediate: true, deep: true },
  )

  /** Another size of the window or the screen: what was at an edge stays there. */
  let room = options.room()
  function resized() {
    const next = options.room()
    if (!placed || held.value) return void (room = next)
    const x = side.x === 'right' ? at.x + next.width - room.width : at.x
    const y = side.y === 'bottom' ? at.y + next.height - room.height : at.y
    room = next
    spring.set(inside({ x, y }))
  }
  onMounted(() => globalThis.addEventListener('resize', resized))
  onBeforeUnmount(() => {
    globalThis.removeEventListener('resize', resized)
    release?.()
    spring.stop()
  })

  return { at, side, held, grab }
}
