<script setup lang="ts">
import { computed } from 'vue'

/** The hours of a day as a curve along the foot of a card. */
const props = defineProps<{ values: readonly number[]; color: string }>()

const WIDTH = 100
const HEIGHT = 32
const points = computed(() => {
  // A day that has just begun has one point, and a curve needs two.
  const values = props.values.length > 1 ? props.values : [0, ...props.values]
  const most = Math.max(...values, 1)
  return values.map((v, i) => `${((i / Math.max(1, values.length - 1)) * WIDTH).toFixed(1)},${(HEIGHT - 2 - (v / most) * (HEIGHT - 5)).toFixed(1)}`)
})
</script>

<template>
  <svg class="curve" :viewBox="`0 0 ${WIDTH} ${HEIGHT}`" preserveAspectRatio="none" aria-hidden="true" :style="{ '--curve': color }">
    <path class="under" :d="`M0,${HEIGHT} L${points.join(' L')} L${WIDTH},${HEIGHT}Z`" />
    <path class="line" :d="`M${points.join(' L')}`" />
  </svg>
</template>

<style scoped>
/* To the edges of the card it stands on. */
.curve {
  flex: none;
  width: calc(100% + 28px);
  height: 40px;
  margin: auto -14px -14px;
}

.line {
  fill: none;
  stroke: var(--curve);
  stroke-width: 2;
  stroke-linejoin: round;
  vector-effect: non-scaling-stroke;
}

.under {
  fill: var(--curve);
  opacity: 0.16;
}
</style>
