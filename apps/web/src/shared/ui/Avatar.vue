<script setup lang="ts">
import { computed } from 'vue'

import { hue } from '@/app/theme'

/** A person as the first letter of the name. The colour comes from the id, so it stays the same everywhere. */
const props = defineProps<{ id: string; name: string; small?: boolean }>()
const letter = computed(() => (props.name.trim()[0] ?? '?').toUpperCase())
const color = computed(() => hue([...props.id].reduce((sum, c) => sum + c.charCodeAt(0), 0)))
</script>

<template>
  <span class="avatar" :class="{ small }" :style="{ '--color': color }" aria-hidden="true">{{ letter }}</span>
</template>

<style scoped>
.avatar {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: color-mix(in srgb, var(--color) 24%, var(--tp-surface));
  color: color-mix(in srgb, var(--color) 60%, var(--tp-text));
  font-size: 13.5px;
  font-weight: 650;
}

.small {
  width: 28px;
  height: 28px;
  font-size: 12px;
}
</style>
