<script setup lang="ts">
import { computed } from 'vue'

import { rem } from '@/shared/lib/rem'

/** What is left, as a ring that empties; what stands in the middle comes in the slot. The number is always written too. */
const props = withDefaults(defineProps<{ left: number | null; color: string; size: number; width?: number }>(), { width: 6 })

const radius = computed(() => 32 - props.width / 2 - 1)
const rest = computed(() => 100 - Math.min(100, Math.max(0, props.left ?? 0)))
</script>

<template>
  <span class="ring" :style="{ width: rem(size), height: rem(size) }">
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" :r="radius" :stroke-width="width" />
      <circle
        class="left"
        cx="32"
        cy="32"
        :r="radius"
        :stroke-width="width"
        pathLength="100"
        :style="{ stroke: color, strokeDashoffset: rest, opacity: left ? 1 : 0 }"
      />
    </svg>
    <span class="middle"><slot /></span>
  </span>
</template>

<style scoped>
.ring {
  position: relative;
  display: inline-grid;
  flex: none;
  place-items: center;
}

svg {
  position: absolute;
  inset: 0;
  transform: rotate(-90deg);
}

circle {
  fill: none;
  stroke: var(--tp-board-track);
}

/* The figure beside it changes at once; the ring follows, as something with a weight. */
.left {
  stroke-dasharray: 100;
  stroke-linecap: round;
  transition:
    stroke-dashoffset 0.9s cubic-bezier(0.2, 0.8, 0.2, 1),
    stroke 0.4s,
    opacity 0.2s;
}

.middle {
  position: relative;
  display: grid;
  place-items: center;
}
</style>
