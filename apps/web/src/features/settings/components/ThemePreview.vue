<script setup lang="ts">
import { computed } from 'vue'

import { ACCENTS, themeSwatches, type Accent } from '@/app/theme'

/** A window in small: how light, dark, or both by turns look with the chosen accent. */
const props = defineProps<{ theme: 'light' | 'dark' | 'auto'; accent: Accent }>()

const colors = computed(() => {
  const side = props.theme === 'dark' ? 'dark' : 'light'
  const { page, surface, line } = themeSwatches(side)
  const both = `linear-gradient(105deg, ${themeSwatches('light').page} 50%, ${themeSwatches('dark').page} 50%)`
  return {
    '--page': props.theme === 'auto' ? both : page,
    '--surface': surface,
    '--line': props.theme === 'auto' ? 'var(--tp-text-faint)' : line,
    '--accent': ACCENTS[props.accent][side].primary,
  }
})
</script>

<template>
  <span class="preview" :style="colors"><i /><i /><i /><i /></span>
</template>

<style scoped>
.preview {
  display: grid;
  grid-template-rows: repeat(3, 1fr);
  grid-template-columns: 22px 1fr;
  gap: 7px 9px;
  width: 100%;
  height: 96px;
  padding: 12px;
  border-radius: var(--tp-radius-card);
  background: var(--page);
}

i {
  border-radius: var(--tp-radius-s);
  background: var(--line);
}

i:first-child {
  grid-row: 1 / 4;
  background: var(--surface);
}

i:nth-child(2) {
  width: 46%;
  background: var(--accent);
}
</style>
