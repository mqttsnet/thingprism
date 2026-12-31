<script setup lang="ts">
import { computed } from 'vue'

import { rem } from '../lib/rem'

/** What is left, as a small ring with the number in it. Orange below twenty, red at nothing, as the system's own. */
const props = withDefaults(defineProps<{ left: number; size?: number }>(), { size: 38 })

const WIDTH = 6
const RADIUS = 28
const color = computed(() => (props.left <= 0 ? 'var(--tp-tint-bad)' : props.left < 20 ? 'var(--tp-tint-wait)' : 'var(--tp-tint-good)'))
</script>

<template>
  <span class="ring" :style="{ width: rem(size), height: rem(size) }">
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" :r="RADIUS" :stroke-width="WIDTH" />
      <circle v-if="left > 0" class="left" cx="32" cy="32" :r="RADIUS" :stroke-width="WIDTH" pathLength="100" :style="{ stroke: color, strokeDashoffset: 100 - left }" />
    </svg>
    <b aria-hidden="true">{{ left }}</b>
  </span>
</template>

<style scoped>
.ring {
  position: relative;
  display: grid;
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
  stroke: color-mix(in srgb, var(--tp-text) 12%, transparent);
}

.left {
  stroke-dasharray: 100;
  stroke-linecap: round;
}

b {
  position: relative;
  font-family: ui-rounded, 'SF Pro Rounded', -apple-system, system-ui, sans-serif;
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
</style>
