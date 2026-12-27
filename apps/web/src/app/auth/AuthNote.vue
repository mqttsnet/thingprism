<script setup lang="ts">
/** What a page of the sign-in has to say: a refusal, a warning, a confirmation. */
withDefaults(defineProps<{ kind?: 'error' | 'warning' | 'info' }>(), { kind: 'error' })
</script>

<template>
  <p class="note" :class="kind" :role="kind === 'error' ? 'alert' : 'status'"><slot /></p>
</template>

<style scoped>
.note {
  margin-top: 14px;
  padding: 10px 13px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  line-height: 1.55;
}

.error,
.warning {
  background: color-mix(in srgb, var(--tp-warning-fill) 14%, var(--tp-surface));
  color: var(--tp-warning);
}
</style>
