<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { boardPalette } from '@/app/theme'
import { detectLocale, type Locale } from '@/shared/i18n'
import { useMedia } from '@/shared/lib/useMedia'
import type { BoardDeed, BoardShape } from '@/shared/native/board'

import type { BoardMessage } from '../../content'
import { SAMPLE_GLANCE, SAMPLE_LOOK } from '../../sample'
import type { Material } from '../../surface/view'
import { EDGE, useGlide } from '../../surface/useGlide'
import type { BoardShell } from '../shell'
import WindowPage from '../WindowPage.vue'
import { pretendContent, pretendLook } from './cases'

/**
 * A desktop for a browser: a wall, a bar with our icon, and the two windows, which do what the desktop app does
 * with them. For whoever works on the board or on the app; everything on it is invented.
 *
 *     /board.html?pretend&part=board&case=low&shape=pill&colour=dark&lang=en&material=solid
 */
const props = defineProps<{ query: URLSearchParams }>()

const language = (props.query.get('lang') as Locale | null) ?? detectLocale()
const material = (props.query.get('material') as Material | null) ?? 'blur'
const systemDark = useMedia('(prefers-color-scheme: dark)')
const systemStill = useMedia('(prefers-reduced-motion: reduce)')

const BAR = 30
const MARGIN = 24

const message = reactive<BoardMessage>({
  content: pretendContent(language, props.query.get('case')),
  look: pretendLook(SAMPLE_LOOK, props.query),
  glance: SAMPLE_GLANCE,
  glass: material === 'native',
  pinned: props.query.has('pinned'),
  held: false,
  side: { x: 'right', y: 'bottom' },
})
const copy = () => JSON.parse(JSON.stringify(message)) as BoardMessage
const dark = computed(() => (message.look.colour === 'auto' ? systemDark.value : message.look.colour === 'dark'))

const listeners = new Set<(message: BoardMessage) => void>()
watch(message, () => listeners.forEach((hear) => hear(copy())), { deep: true })

/** The last thing that was asked of the app. */
const asked = ref('')
function carryOut(what: BoardDeed) {
  asked.value = what
  const { look } = message
  if (what === 'fold') look.shape = look.shape === 'pill' ? 'board' : 'pill'
  if (what === 'on' || what === 'off') look.on = what === 'on'
}

const shellOf = (shape: (shape: BoardShape) => void, drag: (event: PointerEvent) => void = () => undefined): BoardShell => ({
  ready: async () => copy(),
  onFilled: (hear) => {
    listeners.add(hear)
    return () => listeners.delete(hear)
  },
  shape,
  drag,
  over: async () => false,
  do: carryOut,
})

// ---------------------------------------------------------------- the board's window

const shape = ref<BoardShape>({ width: 0, height: 0, cards: [] })
const frame = ref<HTMLElement | null>(null)
/** The edges of the screen are measured at the cards. */
const cards = computed(() => {
  const right = Math.max(0, ...shape.value.cards.map((c) => c.x + c.w))
  const bottom = Math.max(0, ...shape.value.cards.map((c) => c.y + c.h))
  return { width: right ? right - MARGIN : 0, height: bottom ? bottom - MARGIN : 0 }
})
const glide = useGlide({
  size: () => cards.value,
  room: () => ({ width: innerWidth, height: innerHeight, top: BAR - EDGE + 10 }),
  still: () => systemStill.value,
  start: () => null,
})
watch(glide.held, (held) => (message.held = held))
watch(glide.side, (side) => (message.side = { ...side }), { immediate: true })
const boardShell = shellOf(
  (next) => (shape.value = next),
  (event) => frame.value && glide.grab(event, frame.value),
)

// ---------------------------------------------------------------- the glance

const over = ref(props.query.get('part') === 'glance')
const stays = ref(message.pinned)
let timer: ReturnType<typeof setTimeout> | undefined
function hover(on: boolean) {
  clearTimeout(timer)
  if (!stays.value) timer = setTimeout(() => (over.value = on), on ? 140 : 220)
}
function press() {
  clearTimeout(timer)
  stays.value = !stays.value
  message.pinned = stays.value
  over.value = stays.value
}
const glanceShape = ref<BoardShape>({ width: 0, height: 0, cards: [] })
const glanceShell = shellOf((next) => (glanceShape.value = next))
</script>

<template>
  <div class="desktop" :style="{ background: boardPalette(dark).wall, color: boardPalette(dark).ink }">
    <header>
      <output>{{ asked }}</output>
      <button type="button" aria-label="ThingPrism" :aria-expanded="over" @pointerenter="hover(true)" @pointerleave="hover(false)" @click="press">
        <i /> {{ message.glance.percent }}%
      </button>
    </header>
    <div
      v-if="message.look.on"
      ref="frame"
      class="window"
      :style="{ width: `${shape.width}px`, height: `${shape.height}px`, transform: `translate(${glide.at.x - MARGIN}px, ${glide.at.y - MARGIN}px)` }"
    >
      <WindowPage part="board" :shell="boardShell" :material="material" />
    </div>
    <Transition name="glance">
      <div v-if="over" class="window peek" :style="{ width: `${glanceShape.width}px`, height: `${glanceShape.height}px` }" @pointerenter="hover(true)" @pointerleave="hover(false)">
        <WindowPage part="glance" :shell="glanceShell" :material="material" />
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.desktop {
  position: fixed;
  overflow: hidden;
  inset: 0;
}

header {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 20px;
  height: 30px;
  padding: 0 40px;
}

header button {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}

header i {
  width: 14px;
  height: 14px;
  border: 2px solid currentcolor;
  border-radius: 4px;
}

.window {
  position: absolute;
  top: 0;
  left: 0;
}

.peek {
  top: 8px;
  right: 12px;
  left: auto;
}

.glance-enter-active,
.glance-leave-active {
  transform-origin: 70% 24px;
  transition:
    opacity 0.18s,
    filter 0.22s,
    scale 0.32s var(--tp-board-spring),
    translate 0.32s var(--tp-board-spring);
}

.glance-enter-from,
.glance-leave-to {
  opacity: 0;
  filter: blur(6px);
  scale: 0.92;
  translate: 0 -6px;
}
</style>
