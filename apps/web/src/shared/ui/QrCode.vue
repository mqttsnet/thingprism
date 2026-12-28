<script setup lang="ts">
import { encode } from 'uqr'
import { computed } from 'vue'

import { PAPER } from '@/app/theme'
import { rem } from '@/shared/lib/rem'

/** Something for a phone's camera. Always dark on light: many cameras do not read it the other way. */
const props = withDefaults(defineProps<{ value: string; label: string; size?: number }>(), { size: 180 })
const code = computed(() => encode(props.value, { ecc: 'M', border: 0 }))
/** One square of the grid for each dark module. */
const path = computed(() => code.value.data.flatMap((row, y) => row.flatMap((dark, x) => (dark ? [`M${x} ${y}h1v1h-1z`] : []))).join(''))
</script>

<template>
  <svg class="code" role="img" :aria-label="label" :viewBox="`0 0 ${code.size} ${code.size}`" :style="{ width: rem(size), height: rem(size) }" shape-rendering="crispEdges">
    <path :d="path" :fill="PAPER.ink" />
  </svg>
</template>

<style scoped>
.code {
  box-sizing: content-box;
  padding: 10px;
  border-radius: var(--tp-radius);
  background: v-bind('PAPER.light');
}
</style>
