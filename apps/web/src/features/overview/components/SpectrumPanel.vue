<script setup lang="ts">
import { computed } from 'vue'

import { hue } from '@/app/theme'
import { useMedia } from '@/shared/lib/useMedia'

import type { Band } from '../bands'
import PrismRays from './PrismRays.vue'
import SpectrumBand from './SpectrumBand.vue'

/** The prism and the bars it turns into, side by side and exactly aligned. */
const props = defineProps<{ bands: readonly Band[]; pulse: number }>()
const emit = defineEmits<{ open: [band: Band]; act: [band: Band] }>()

const small = useMedia('(max-width: 900px)')
const rays = computed(() => props.bands.map((band, i) => ({ key: band.key, color: hue(i), dim: band.dim })))
</script>

<template>
  <div class="spectrum">
    <PrismRays :bands="rays" :small="small" :pulse="pulse" />
    <ul>
      <SpectrumBand v-for="(band, i) in bands" :key="band.key" :band="band" :color="hue(i)" @open="emit('open', band)" @act="emit('act', band)" />
    </ul>
  </div>
</template>

<style scoped>
.spectrum {
  display: grid;
  flex: none;
  grid-template-columns: auto minmax(0, 1fr);
  margin: 4px 0 18px;
}

ul {
  align-self: center;
}

/* The bars grow out of the glass when the page opens. */
ul :deep(.meter i) {
  animation: grow 0.7s 0.3s var(--tp-spring) backwards;
}

@keyframes grow {
  from {
    transform: scaleX(0);
  }
}
</style>
