<script setup lang="ts">
import { computed } from 'vue'

import { BRAND_ICONS, iconName, symbolId } from '../icons/sprite'
import { rem } from '../lib/rem'

/** A line icon, or the logo of a vendor or application, by the name of its file in assets/icons. */
const props = withDefaults(defineProps<{ name: string | null | undefined; size?: number }>(), { size: 19 })

const file = computed(() => iconName(props.name))
</script>

<template>
  <svg
    class="icon"
    :class="{ brand: BRAND_ICONS.has(file) }"
    :style="{ width: rem(size), height: rem(size) }"
    aria-hidden="true"
    focusable="false"
  >
    <use :href="`#${symbolId(file)}`" />
  </svg>
</template>

<style scoped>
.icon {
  display: block;
  flex: none;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.65;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.brand {
  fill: currentColor;
  stroke: none;
}
</style>
