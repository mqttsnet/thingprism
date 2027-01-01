<script setup lang="ts">
export type Tone = 'ok' | 'warn' | 'error' | 'off' | 'busy'

/** Colour beside a word that says the same; never the only sign of a state. */
defineProps<{ tone: Tone }>()
</script>

<template>
  <i :class="['dot', tone]" aria-hidden="true" />
</template>

<style scoped>
.dot {
  display: inline-block;
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--tp-success-fill);
}

.warn {
  background: var(--tp-warning-fill);
}

.error {
  background: var(--tp-error-fill);
}

.off {
  background: var(--tp-text-faint);
}

.busy {
  background: var(--tp-secondary);
  animation: tp-blink 0.9s ease-in-out infinite alternate;
}
</style>
