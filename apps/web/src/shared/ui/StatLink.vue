<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'

/** A number that opens the page behind it. */
defineProps<{ value: string | number | undefined; label: string; to?: RouteLocationRaw }>()
</script>

<template>
  <component :is="to ? 'RouterLink' : 'div'" :to="to" class="stat">
    <b>{{ value ?? '–' }}</b>
    <span class="tp-sub">{{ label }}</span>
  </component>
</template>

<style scoped>
.stat {
  text-decoration: none;
}

b {
  display: block;
  font-size: 25px;
  font-weight: 640;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
  line-height: 1.2;
}

a.stat:hover b {
  text-decoration: underline;
  text-decoration-color: var(--tp-text-faint);
  text-underline-offset: 4px;
}
</style>
