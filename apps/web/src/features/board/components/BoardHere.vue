<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'

import { useLook } from '@/app/look'
import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import type { BoardDeed, BoardShape } from '@/shared/native/board'
import { toastDone } from '@/shared/ui/toast'

import type { BoardContent } from '../content'
import BoardFloat from '../surface/BoardFloat.vue'
import BoardGround from '../surface/BoardGround.vue'
import { placeIn, placeOf, readPlace } from '../place'
import { useBoard } from '../store'
import { useGlide } from '../surface/useGlide'
import { useBoardDeeds } from '../useBoardDeeds'
import { useBoardFacts } from '../useBoardFacts'

/** The same board on our own page, for a browser: it cannot leave the page there. */

/** A chat and a terminal need all of it, and where the board is set up it is seen already. */
const NOT_HERE = ['chat', 'terminal', 'settings-board']
/** The bar at the top, and the strip at the foot with what the accounts in use have left. */
const BARS = { top: 40, bottom: 34 }
/** The rail is as wide as somebody chose it (设置 → 外观), and written in rem like every length. */
const railWidth = () => {
  const root = getComputedStyle(document.documentElement)
  return (parseFloat(root.getPropertyValue('--tp-rail')) || 0) * (parseFloat(root.fontSize) || 16)
}

const route = useRoute()
const board = useBoard()
const look = useLook()
const preferences = usePreferences()
const shown = computed(() => !NOT_HERE.includes(String(route.name)) && board.items.length > 0)
const facts = useBoardFacts({ look: () => board.look, wanted: shown })
const content = computed(() => facts.value && ({ ...facts.value, at: '' } as BoardContent))

const size = ref({ width: 0, height: 0 })
const shape = ({ width, height }: BoardShape) => (size.value = { width, height })
const root = ref<HTMLElement | null>(null)
const screen = () => ({ width: innerWidth, height: innerHeight })
const glide = useGlide({
  size: () => size.value,
  room: () => ({ ...screen(), ...BARS, left: railWidth() }),
  still: () => look.still,
  start: () => placeIn(readPlace(preferences.boardPlace), size.value, screen()),
  onRest: ({ x, y, side }) => (preferences.boardPlace = JSON.stringify(placeOf({ x, y }, side, size.value, screen()))),
})

const carryOut = useBoardDeeds()
function act(what: BoardDeed) {
  carryOut(what)
  if (what === 'off') toastDone(t('board.turnedOff'), { label: t('common.undo'), run: () => board.set('on', true) })
}

const dark = computed(() => (board.look.colour === 'auto' ? look.dark : board.look.colour === 'dark'))
</script>

<template>
  <Teleport to="body">
    <div
      v-if="shown && content"
      ref="root"
      class="here"
      :style="{ width: `${size.width}px`, height: `${size.height}px`, transform: `translate(${glide.at.x}px, ${glide.at.y}px)` }"
    >
      <BoardGround :content="content" :dark="dark" :clear="board.look.clear" class="ground">
        <BoardFloat :look="{ ...board.look, still: look.still }" :side="glide.side" :held="glide.held.value" @do="act" @shape="shape" @drag="(event) => root && glide.grab(event, root)" />
      </BoardGround>
    </div>
  </Teleport>
</template>

<style scoped>
.here {
  position: fixed;
  z-index: var(--tp-z-drawer);
  top: 0;
  left: 0;
}

/* A drawer and the bar of a selection have their buttons where the board likes to lie. */
body:has(.tp-drawer:not([inert])) .here,
body:has(.tp-selection-toolbar) .here {
  visibility: hidden;
}

.ground {
  position: absolute;
  inset: 0;
}
</style>
