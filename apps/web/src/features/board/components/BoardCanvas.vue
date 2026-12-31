<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'

import { useLook } from '@/app/look'
import { t } from '@/shared/i18n/text'
import { rem } from '@/shared/lib/rem'
import { useBox } from '@/shared/lib/useBox'

import { BOARD_KINDS, type BoardContent, type BoardItem } from '../content'
import { useBoard } from '../store'
import BoardCard from '../surface/BoardCard.vue'
import BoardGrid from '../surface/BoardGrid.vue'
import BoardGround from '../surface/BoardGround.vue'
import { columnsOf, nearestSize, pack, sizeOf } from '../surface/layout'
import { unit, useBoardHand } from './useBoardHand'

/** Where the board is put together: the cards as they will float, with handles, over a wall that shows what glass does. */
defineProps<{ content: BoardContent; dark: boolean }>()
const selected = defineModel<string | null>('selected', { required: true })
const emit = defineEmits<{ say: [text: string]; remove: [id: string]; open: [] }>()

const PAD = { side: 22, top: 24 }
/** Higher than this it is drawn smaller, so that the library below stays in sight. */
const HIGHEST = 340
const LEAST = 200

const board = useBoard()
const look = useLook()
const root = ref<HTMLElement | null>(null)
const box = useBox(() => root.value)

const columns = computed(() => columnsOf(board.look))
const packed = computed(() => pack(board.items, columns.value))
const scale = computed(() => Math.min(1, ((box.value?.width ?? 600) - 2 * PAD.side) / packed.value.w, HIGHEST / packed.value.h))
const height = computed(() => Math.max(LEAST, packed.value.h * scale.value + 2 * PAD.top))

const nameOf = (item: BoardItem) => t(`board.kinds.${item.kind}.name`)
const labelOf = (item: BoardItem, index: number) => t('board.card', { name: nameOf(item), size: t(`board.sizes.${item.size}`), place: index + 1 })

const hand = useBoardHand({
  items: () => board.items,
  columns: () => columns.value,
  order: (items) => board.set('items', items),
  canvas: () => {
    if (!root.value) return null
    const at = root.value.getBoundingClientRect()
    const u = unit()
    return { box: at, scale: scale.value, left: at.left + (at.width - packed.value.w * scale.value * u) / 2, top: at.top + PAD.top * u }
  },
  still: () => look.still,
  dropped: (item) => {
    selected.value = item.id
    say(item.id)
  },
})
const held = hand.held

/** Out of the library: `item` is made when it is taken. */
defineExpose({ take: (event: PointerEvent, item: () => BoardItem, from: HTMLElement, press: () => void) => hand.down(event, item, from, true, press) })

function press(id: string) {
  selected.value = selected.value === id ? null : id
}

function say(id: string) {
  const at = board.items.findIndex((item) => item.id === id)
  if (at >= 0) emit('say', t('board.moved', { name: nameOf(board.items[at]!), place: at + 1, count: board.items.length }))
}

const STEPS: Record<string, number> = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }
function key(event: KeyboardEvent, item: BoardItem, index: number) {
  const step = STEPS[event.key]
  if (step) {
    event.preventDefault()
    const to = index + step
    if (to < 0 || to >= board.items.length) return
    board.move(item.id, to)
    say(item.id)
  } else if (event.key === 'Delete' || event.key === 'Backspace') {
    event.preventDefault()
    emit('remove', item.id)
    // Where one was removed there is the next one, for the next press.
    void nextTick(() => root.value?.querySelector<HTMLElement>(`[data-item="${board.items[Math.min(index, board.items.length - 1)]?.id}"] .handle`)?.focus())
  } else if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    selected.value = item.id
    emit('open')
  } else if (event.key === 'Escape' && selected.value) {
    event.stopPropagation()
    selected.value = null
  }
}

/** Pulling the corner: the size that comes nearest is taken at once. */
function pull(event: PointerEvent, item: BoardItem) {
  if (event.button !== 0) return
  event.preventDefault()
  event.stopPropagation()
  const corner = event.currentTarget as HTMLElement
  corner.setPointerCapture?.(event.pointerId)
  selected.value = item.id
  const { w, h } = sizeOf(item.size)
  const k = scale.value * unit()
  const move = (e: PointerEvent) => {
    const size = nearestSize(BOARD_KINDS[item.kind], w + (e.clientX - event.clientX) / k, h + (e.clientY - event.clientY) / k)
    if (size !== board.items.find((entry) => entry.id === item.id)?.size) board.change(item.id, { size })
  }
  const end = () => {
    corner.removeEventListener('pointermove', move)
    corner.removeEventListener('pointerup', end)
    corner.removeEventListener('pointercancel', end)
  }
  corner.addEventListener('pointermove', move)
  corner.addEventListener('pointerup', end)
  corner.addEventListener('pointercancel', end)
}
</script>

<template>
  <BoardGround :content="content" :dark="dark" :clear="board.look.clear">
    <div ref="root" class="canvas" :style="{ height: rem(height) }" @pointerdown.self="selected = null">
      <p v-if="!board.items.length" class="empty">{{ t('board.empty') }}</p>
      <BoardGrid :items="board.items" :columns="columns" :scale="scale" :lifted="held?.item.id" class="grid" :style="{ top: rem(PAD.top) }">
        <template #default="{ item, index }">
          <div
            class="handle"
            :class="{ on: selected === item.id }"
            role="button"
            tabindex="0"
            :aria-label="labelOf(item, index)"
            :aria-pressed="selected === item.id"
            aria-describedby="board-keys"
            @pointerdown="hand.down($event, () => item, $event.currentTarget as HTMLElement, false, () => press(item.id))"
            @keydown="key($event, item, index)"
          />
          <button type="button" class="off" tabindex="-1" :aria-label="t('board.takeOff', { name: nameOf(item) })" @click="emit('remove', item.id)" />
          <span v-if="BOARD_KINDS[item.kind].length > 1" class="corner" aria-hidden="true" @pointerdown="pull($event, item)" />
        </template>
      </BoardGrid>
    </div>
    <p id="board-keys" class="tp-visually-hidden">{{ t('board.keys') }}</p>
  </BoardGround>
  <Teleport to="body">
    <BoardGround v-if="held" :content="content" :dark="dark" :clear="board.look.clear" class="hand" aria-hidden="true">
      <div
        class="ghost"
        :class="{ leaving: held.leaving }"
        :style="{ width: rem(sizeOf(held.item.size).w), height: rem(sizeOf(held.item.size).h), transform: `translate(${held.x}px, ${held.y}px) scale(${held.scale})` }"
      >
        <BoardCard :item="held.item" />
      </div>
    </BoardGround>
  </Teleport>
</template>

<style scoped>
.canvas {
  position: relative;
  overflow: hidden;
  border-radius: calc(16px * var(--tp-corner));
  background: var(--tp-board-wall);
  transition: height var(--tp-board-spring-time) var(--tp-board-spring);
}

.empty {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  color: var(--tp-board-muted);
}

/* In the middle, and it stays there while it gets wider. */
.grid {
  margin: 0 auto;
}

.handle {
  position: absolute;
  inset: 0;
  border-radius: 22px;
  outline-offset: 3px;
  cursor: grab;
  touch-action: none;
}

.handle:focus-visible {
  outline: 2px solid var(--tp-focus);
}

.on {
  box-shadow: 0 0 0 2.5px var(--tp-focus);
}

/* Both come with the pointer: a board one looks at has no handles. */
.off {
  position: absolute;
  z-index: 1;
  top: -7px;
  left: -7px;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--tp-board-ink);
  opacity: 0;
  transform: scale(0.6);
  transition:
    opacity 0.2s,
    transform 0.2s;
}

/* Larger to the hand than to the eye. */
.off::before {
  content: '';
  position: absolute;
  inset: -8px;
}

.off::after {
  content: '';
  position: absolute;
  top: 11px;
  right: 7px;
  left: 7px;
  height: 2px;
  border-radius: 1px;
  background: rgb(var(--tp-board-ground));
}

.handle:is(:hover, :focus-visible, .on) ~ .off,
.off:is(:hover, :focus-visible) {
  opacity: 1;
  transform: none;
}

.corner {
  position: absolute;
  right: -3px;
  bottom: -3px;
  width: 30px;
  height: 30px;
  opacity: 0;
  cursor: nwse-resize;
  touch-action: none;
  transition: opacity 0.2s;
}

.corner::after {
  content: '';
  position: absolute;
  right: 3px;
  bottom: 3px;
  width: 19px;
  height: 19px;
  border: solid var(--tp-board-ink);
  border-width: 0 4px 4px 0;
  border-radius: 0 0 19px 0;
  opacity: 0.7;
}

.handle:is(:hover, :focus-visible, .on) ~ .corner,
.corner:hover {
  opacity: 1;
}

.ghost {
  position: fixed;
  z-index: var(--tp-z-toast);
  top: 0;
  left: 0;
  filter: drop-shadow(0 18px 26px rgb(0 0 0 / 0.22));
  pointer-events: none;
  transform-origin: 0 0;
  will-change: transform;
}

.leaving {
  opacity: 0;
  transition: opacity 0.35s;
}
</style>
