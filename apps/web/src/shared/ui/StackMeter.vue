<script setup lang="ts">
import { rem } from '../lib/rem'

/** Several shares of one whole in one bar: what each member still has, or what tokens were spent on. */
export interface Share {
  key: string
  label: string
  /** Percent of the whole bar. */
  size: number
  color: string
}

defineProps<{ shares: readonly Share[]; label: string; height?: number }>()
</script>

<template>
  <div class="stack" role="img" :aria-label="label" :style="{ height: rem(height ?? 8) }">
    <i v-for="share in shares" :key="share.key" :title="share.label" :style="{ width: `${share.size}%`, background: share.color }" />
  </div>
</template>

<style scoped>
.stack {
  display: flex;
  gap: 3px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--tp-track);
}

i {
  border-radius: 2px;
  transition: width 0.9s var(--tp-spring);

  @starting-style {
    width: 0 !important;
  }
}
</style>
