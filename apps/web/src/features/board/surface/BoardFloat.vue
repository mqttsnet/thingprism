<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import type { BoardDeed, BoardShape } from '@/shared/native/board'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { BoardLook, BoardSide } from '../content'
import BoardGrid from './BoardGrid.vue'
import BoardPill from './BoardPill.vue'
import { columnsOf, CORNER, pack } from './layout'

/**
 * The board as it floats: cards, or a pill that opens into them while the pointer is on it, and three buttons that
 * come with the pointer. It hangs on one of its corners (`side`), so it opens away from the edge of the screen.
 * Who has it on the screen gives it room (`shape`) and moves it (`drag`).
 */
const props = withDefaults(defineProps<{ look: BoardLook; side: BoardSide; held?: boolean; /** The room around the cards, in px. */ margin?: number; /** Whoever gives it room does so at once, and what is still seen would be cut off. */ atOnce?: boolean; /** Asked when the page hears that the pointer has left: whether that is so. */ stillOver?: () => Promise<boolean> }>(), { margin: 0, stillOver: undefined })
const emit = defineEmits<{ do: [what: BoardDeed]; shape: [shape: BoardShape]; drag: [event: PointerEvent] }>()

const HOVER = { open: 160, close: 260 }
const PILL = { height: 38, corner: 19 }
const DRAG_FROM = 3
const FADE = 200

const open = ref(false)
const pillWidth = ref(0)
const scale = computed(() => props.look.size / 100)
const columns = computed(() => columnsOf(props.look))
const folded = computed(() => props.look.shape === 'pill' && !open.value)

// ---------------------------------------------------------------- how much room it takes

const shape = computed((): BoardShape => {
  const [k, m] = [scale.value, props.margin]
  if (folded.value) {
    const [w, h] = [pillWidth.value * k, PILL.height * k]
    return { width: w + 2 * m, height: h + 2 * m, cards: [{ id: 'pill', x: m, y: m, w, h, r: PILL.corner * k }] }
  }
  const { at, w, h } = pack(props.look.items, columns.value)
  const cards = props.look.items.map(({ id }, i) => ({ id, x: m + at[i]!.x * k, y: m + at[i]!.y * k, w: at[i]!.w * k, h: at[i]!.h * k, r: CORNER * k }))
  return { width: w * k + 2 * m, height: h * k + 2 * m, cards }
})

let later: ReturnType<typeof setTimeout> | undefined
watch(
  () => JSON.stringify(shape.value),
  () => {
    clearTimeout(later)
    if (folded.value && !pillWidth.value) return // not measured yet
    // Folding: the cards fade before the room for them is gone.
    const wait = folded.value && !props.atOnce ? FADE : 0
    const tell = () => emit('shape', shape.value)
    if (wait) later = setTimeout(tell, wait)
    else tell()
  },
  { immediate: true, flush: 'post' },
)

const pill = ref<HTMLElement | null>(null)
let observer: ResizeObserver | undefined
onMounted(() => {
  if (!globalThis.ResizeObserver) return
  observer = new ResizeObserver(() => pill.value?.offsetWidth && (pillWidth.value = pill.value.offsetWidth))
  watch(pill, (now, before) => (before && observer?.unobserve(before), now && observer?.observe(now)), { immediate: true, flush: 'post' })
})

// ---------------------------------------------------------------- the pill opens under the pointer, and the buttons come

/**
 * A page whose window changes its size under the pointer also hears of places from before, where the pointer is
 * beside it: the pill would close, open and close again. So a pointer that left is asked for before that counts,
 * and asked for again as long as it is there after all: nobody says a second time that it leaves.
 */
const over = ref(false)
let opens: ReturnType<typeof setTimeout> | undefined
let closes: ReturnType<typeof setTimeout> | undefined
let visit = 0
function enter() {
  visit++
  clearTimeout(closes)
  over.value = true
  if (props.look.shape !== 'pill' || props.held) return
  clearTimeout(opens)
  opens = setTimeout(() => (open.value = true), HOVER.open)
}
function leave() {
  const mine = ++visit
  for (const timer of [opens, closes]) clearTimeout(timer)
  closes = setTimeout(async () => {
    const there = await props.stillOver?.()
    if (mine !== visit) return
    if (there) return leave()
    over.value = open.value = false
  }, HOVER.close)
}
watch(
  () => props.look.shape,
  () => {
    clearTimeout(opens)
    open.value = false
  },
)
watch(
  () => props.held,
  (held) => held && clearTimeout(opens),
)
onBeforeUnmount(() => {
  visit++
  for (const timer of [later, opens, closes]) clearTimeout(timer)
  observer?.disconnect()
})

// ---------------------------------------------------------------- a press is a click until it moves

let from: { x: number; y: number } | null = null
let dragged = false
function down(event: PointerEvent) {
  dragged = false
  lift()
  if (event.button !== 0 || (event.target as Element).closest('.tools')) return
  from = { x: event.clientX, y: event.clientY }
  // Somebody who throws the pill is beside it with the first movement.
  addEventListener('pointermove', move)
  addEventListener('pointerup', lift)
}
function move(event: PointerEvent) {
  if (!from || !(event.buttons & 1) || Math.hypot(event.clientX - from.x, event.clientY - from.y) <= DRAG_FROM) return
  lift()
  dragged = true
  emit('drag', event)
}
function lift() {
  from = null
  removeEventListener('pointermove', move)
  removeEventListener('pointerup', lift)
}
onBeforeUnmount(lift)
/** What was dragged was not clicked. */
function click(event: MouseEvent) {
  if (!dragged) return
  dragged = false
  event.stopPropagation()
}
</script>

<template>
  <div
    class="float"
    :class="[side.x, side.y, { held, over }]"
    :style="{ '--margin': `${margin}px` }"
    role="region"
    :aria-label="t('board.title')"
    @pointerenter="enter"
    @pointerleave="leave"
    @pointerdown="down"
    @click.capture="click"
    @contextmenu.prevent
  >
    <Transition name="fade">
      <div v-if="folded" ref="pill" class="folded" :style="{ transform: `scale(${scale})` }" role="button" tabindex="0" @keydown.enter="open = true" @keydown.space.prevent="open = true">
        <span class="tp-visually-hidden">{{ t('board.expand') }}</span>
        <BoardPill :items="look.items" />
      </div>
    </Transition>
    <Transition name="cards">
      <div v-if="!folded" class="open">
        <BoardGrid :items="look.items" :columns="columns" :scale="scale" live @do="(what) => emit('do', what)" />
        <div class="tools">
          <button type="button" :aria-label="t(look.shape === 'pill' ? 'board.expand' : 'board.fold')" :title="t(look.shape === 'pill' ? 'board.expand' : 'board.fold')" @click="emit('do', 'fold')">
            <Icon :name="look.shape === 'pill' ? 'cards' : 'rows'" :size="13" />
          </button>
          <button type="button" :aria-label="t('board.edit')" :title="t('board.edit')" @click="emit('do', 'edit')"><Icon name="sliders" :size="13" /></button>
          <button type="button" :aria-label="t('board.off')" :title="t('board.off')" @click="emit('do', 'off')"><Icon name="x" :size="13" /></button>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
/* On its corner: whatever is inside gets larger away from it. */
.float {
  position: absolute;
  cursor: default;
  touch-action: none;
}

.right {
  right: var(--margin);
}

.left {
  left: var(--margin);
}

.top {
  top: var(--margin);
}

.bottom {
  bottom: var(--margin);
}

.held {
  cursor: grabbing;
}

/* The pill and the cards change places on the same corner. */
.folded,
.open {
  position: relative;
  width: max-content;
}

.folded {
  border-radius: 19px;
}

.right > * {
  transform-origin: 100% 0;
}

.left > * {
  transform-origin: 0 0;
}

.bottom.right > * {
  transform-origin: 100% 100%;
}

.bottom.left > * {
  transform-origin: 0 100%;
}

.fade-leave-active,
.cards-leave-active {
  position: absolute;
}

.right > .fade-leave-active,
.right > .cards-leave-active {
  right: 0;
}

.bottom > .fade-leave-active,
.bottom > .cards-leave-active {
  bottom: 0;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.18s;
}

.cards-enter-active,
.cards-leave-active {
  transition:
    opacity 0.2s,
    filter 0.24s,
    scale 0.32s var(--tp-board-spring);
}

.fade-enter-from,
.fade-leave-to,
.cards-enter-from,
.cards-leave-to {
  opacity: 0;
}

/* Glass arrives as a material: out of focus and a little smaller, from the corner it hangs on. */
.cards-enter-from,
.cards-leave-to {
  filter: blur(8px);
  scale: 0.94;
}

.tools {
  position: absolute;
  z-index: 1;
  top: -21px;
  display: flex;
  gap: 5px;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.2s;
}

.right .tools {
  right: 9px;
}

.left .tools {
  left: 9px;
}

/* Not with the keyboard on a card: the system gives it to the first one when the window comes. */
.over .tools,
.tools:focus-within {
  opacity: 1;
  pointer-events: auto;
}

.held .tools {
  opacity: 0;
}

.tools button {
  display: grid;
  place-items: center;
  width: 27px;
  height: 27px;
  border-radius: 50%;
  background: rgb(var(--tp-board-ground));
  box-shadow:
    0 2px 8px rgb(0 0 0 / 0.25),
    0 0 0 0.5px var(--tp-board-edge);
  color: var(--tp-board-ink);
}

.tools button:active {
  transform: scale(0.94);
}
</style>
