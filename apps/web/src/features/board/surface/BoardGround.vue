<script setup lang="ts">
import './board.css'

import { computed } from 'vue'

import { boardPalette, boardVariables } from '@/app/theme'
import { useMedia } from '@/shared/lib/useMedia'
import { useNow } from '@/shared/lib/useNow'

import type { BoardContent } from '../content'
import { provideBoard, type Material } from './view'

/** What cards lie on: the facts for them, their colours, and what they are made of. */
const props = withDefaults(
  defineProps<{
    content: BoardContent
    dark: boolean
    material?: Material
    /** How much shows through, 0 to 90 percent. */
    clear?: number
  }>(),
  { material: 'blur', clear: 55 },
)

// Often enough that a minute is over when it is over.
const now = useNow(10_000)
provideBoard(() => ({ content: props.content, now: now.value, dark: props.dark }))

const moreContrast = useMedia('(prefers-contrast: more)')
const lessTransparency = useMedia('(prefers-reduced-transparency: reduce)')
const plain = computed(() => moreContrast.value || lessTransparency.value)
/** The less there is behind a card, the less may show through: words are read on whatever lies there. */
const ground = computed(() => (plain.value ? 1 : 1 - (props.clear / 100) * (props.material === 'solid' ? 0.16 : 0.75)))
const variables = computed(() => ({ ...boardVariables(boardPalette(props.dark, moreContrast.value)), '--ground': String(ground.value) }))
</script>

<template>
  <div class="tp-board" :data-material="material" :data-plain="plain || undefined" :style="[variables, { colorScheme: dark ? 'dark' : 'light' }]"><slot /></div>
</template>

<style>
/* One card, the pill and the glance are made of the same, and each says where it stands. Under the system's own
   glass we draw none of it. */
.tp-board .glass {
  background: rgba(var(--tp-board-ground), var(--ground));
  box-shadow:
    0 0 0 0.5px var(--tp-board-edge),
    var(--tp-board-shadow);
  backdrop-filter: blur(34px) saturate(1.8);
  -webkit-backdrop-filter: blur(34px) saturate(1.8);
}

/* Light on the edge at the upper left and the lower right. */
.tp-board .glass::before {
  content: '';
  position: absolute;
  inset: 0;
  padding: 1px;
  border-radius: inherit;
  background: var(--tp-board-shine);
  pointer-events: none;
  mask:
    linear-gradient(#000 0 0) content-box exclude,
    linear-gradient(#000 0 0);
}

/* A window has only so much room around its cards. */
.tp-board[data-material='solid'] .glass {
  box-shadow:
    0 0 0 0.5px var(--tp-board-edge),
    0 5px 16px -6px rgb(0 0 0 / 0.3);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}

.tp-board[data-material='native'] .glass {
  background: none;
  box-shadow: none;
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}

.tp-board[data-material='native'] .glass::before {
  display: none;
}

.tp-board[data-plain] .glass {
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
}

@media (prefers-contrast: more) {
  .tp-board:not([data-material='native']) .glass {
    box-shadow: 0 0 0 1.5px var(--tp-board-edge);
  }

  .tp-board .glass::before {
    display: none;
  }
}
</style>
