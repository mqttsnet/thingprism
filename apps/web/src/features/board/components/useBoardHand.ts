import { onBeforeUnmount, shallowRef } from 'vue'

import { releaseVelocity } from '@/shared/motion/gesture'
import { createSpring, followPointer, type Spring } from '@/shared/motion/spring'

import type { BoardItem } from '../content'
import { nearestOrder, pack, sizeOf } from '../surface/layout'

/** A card in the hand: where it is on the screen, how large, and whether it is on its way out. */
export interface Held {
  item: BoardItem
  x: number
  y: number
  scale: number
  /** Let go, and gliding to its place. */
  landing: boolean
  /** Back to where it was taken from, because it was let go beside the board. */
  leaving: boolean
}

/** Further than this and a press is a drag. */
const HOLD = 5
/** In the hand a card is a little nearer. */
const LIFTED = 1.04

interface Options {
  items: () => readonly BoardItem[]
  columns: () => number
  order: (items: BoardItem[]) => void
  /** The canvas on the screen, how its cards are scaled, and the upper left corner of the first (all in screen px). */
  canvas: () => { box: DOMRect; scale: number; left: number; top: number } | null
  still: () => boolean
  dropped: (item: BoardItem, fresh: boolean) => void
}

/** Screen px of one px of the styles, which are shipped in rem. */
export const unit = () => parseFloat(getComputedStyle(document.documentElement).fontSize) / 16 || 1

/**
 * Taking a card in the hand, on the board or out of the library: it stays under the pointer where it was taken, the
 * others make room, and let go it glides into its place with the speed of the hand. It can be caught while it does.
 */
export function useBoardHand(options: Options) {
  const held = shallowRef<Held | null>(null)
  let flight: Spring<'x' | 'y' | 'scale'> | undefined
  let growth: Spring<'scale'> | undefined
  let release: (() => void) | undefined

  function put(change: Partial<Held>) {
    if (held.value) held.value = { ...held.value, ...change }
  }

  function done() {
    flight?.stop()
    growth?.stop()
    held.value = null
  }

  /** `press`: a click. Moved further than a little, it is a drag. */
  function down(event: PointerEvent, item: () => BoardItem, from: HTMLElement, fresh: boolean, press: () => void) {
    if (event.button !== 0 || release) return
    const { clientX, clientY, pointerId } = event
    const move = (e: PointerEvent) => {
      if (e.pointerId !== pointerId || Math.hypot(e.clientX - clientX, e.clientY - clientY) <= HOLD) return
      off()
      lift(event, e, item(), from, fresh)
    }
    const up = (e: PointerEvent) => {
      if (e.pointerId !== pointerId) return
      off()
      if (e.type === 'pointerup') press()
    }
    const off = () => {
      release = undefined
      globalThis.removeEventListener('pointermove', move)
      globalThis.removeEventListener('pointerup', up)
      globalThis.removeEventListener('pointercancel', up)
    }
    release = off
    globalThis.addEventListener('pointermove', move)
    globalThis.addEventListener('pointerup', up)
    globalThis.addEventListener('pointercancel', up)
  }

  function lift(start: PointerEvent, first: PointerEvent, item: BoardItem, from: HTMLElement, fresh: boolean) {
    // Caught in flight: from where it is, not from where it was going.
    const flying = held.value?.item.id === item.id && held.value.landing ? held.value : null
    flight?.stop()
    const box = from.getBoundingClientRect()
    const natural = sizeOf(item.size)
    const at = flying ?? { x: box.left, y: box.top, scale: box.width / (natural.w * unit()) }
    const [gx, gy] = [(start.clientX - at.x) / at.scale, (start.clientY - at.y) / at.scale]
    const before = [...options.items()]
    const home = { x: box.left, y: box.top, scale: box.width / (natural.w * unit()) }
    const pointer = followPointer()
    pointer.add(first)
    let last = first
    let inside = !fresh

    held.value = { item, x: at.x, y: at.y, scale: at.scale, landing: false, leaving: false }
    const follow = (scale: number) => put({ x: last.clientX - gx * scale, y: last.clientY - gy * scale, scale })
    growth = createSpring({ scale: at.scale }, (now) => follow(now.scale), options.still)
    growth.to({ scale: (options.canvas()?.scale ?? 1) * LIFTED }, { response: 0.25 })

    const move = (e: PointerEvent) => {
      if (e.pointerId !== start.pointerId) return
      pointer.add(e)
      last = e
      follow(held.value!.scale)
      const canvas = options.canvas()
      if (!canvas) return
      const over = e.clientX > canvas.box.left && e.clientX < canvas.box.right && e.clientY > canvas.box.top && e.clientY < canvas.box.bottom
      if (over) {
        const items = inside ? options.items() : [...options.items(), item]
        inside = true
        const { x, y, scale } = held.value!
        const k = canvas.scale * unit()
        const middle = { x: (x + (natural.w * unit() * scale) / 2 - canvas.left) / k, y: (y + (natural.h * unit() * scale) / 2 - canvas.top) / k }
        const next = nearestOrder(items, item.id, options.columns(), middle.x, middle.y)
        if (next.length !== options.items().length || next.some((entry, i) => entry.id !== options.items()[i]!.id)) options.order(next)
      } else if (fresh && inside) {
        inside = false
        options.order(options.items().filter((entry) => entry.id !== item.id))
      }
    }

    const end = (e: Event, given = false) => {
      release?.()
      growth?.stop()
      if (given) options.order(before)
      const speed = given ? { x: 0, y: 0 } : { x: releaseVelocity(pointer.samples('x'), e.timeStamp), y: releaseVelocity(pointer.samples('y'), e.timeStamp) }
      const { x, y, scale } = held.value!
      flight = createSpring({ x, y, scale }, (now) => put(now), options.still)
      const canvas = options.canvas()
      const stays = canvas && options.items().some((entry) => entry.id === item.id)
      put({ landing: true, leaving: !stays })
      if (!stays) return flight.to(home, { speed, response: 0.35, rest: done })
      if (!given) options.dropped(item, fresh)
      const place = pack(options.items(), options.columns()).at[options.items().findIndex((entry) => entry.id === item.id)]!
      const k = canvas.scale * unit()
      // The canvas may just now be getting another size; where it will lie then is known.
      const target = options.canvas() ?? canvas
      flight.to({ x: target.left + place.x * k, y: target.top + place.y * k, scale: canvas.scale }, { speed, damping: 0.86, response: 0.35, rest: done })
    }
    const up = (e: PointerEvent) => e.pointerId === start.pointerId && end(e, e.type === 'pointercancel')
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      end(e, true)
    }
    globalThis.addEventListener('pointermove', move)
    globalThis.addEventListener('pointerup', up)
    globalThis.addEventListener('pointercancel', up)
    globalThis.addEventListener('keydown', key, true)
    release = () => {
      release = undefined
      globalThis.removeEventListener('pointermove', move)
      globalThis.removeEventListener('pointerup', up)
      globalThis.removeEventListener('pointercancel', up)
      globalThis.removeEventListener('keydown', key, true)
    }
    move(first)
  }

  onBeforeUnmount(() => {
    release?.()
    done()
  })
  return { held, down }
}
