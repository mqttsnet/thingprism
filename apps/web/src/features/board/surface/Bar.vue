<script setup lang="ts">
/** What is left, as a bar. The number is always written beside it. */
defineProps<{ left: number | null; color: string }>()
</script>

<template>
  <span class="bar" aria-hidden="true"><i :style="{ transform: `scaleX(${Math.min(100, Math.max(0, left ?? 0)) / 100})`, background: color }" /></span>
</template>

<style scoped>
.bar {
  display: block;
  flex: none;
  overflow: hidden;
  height: 5px;
  border-radius: 999px;
  background: var(--tp-board-track);
}

i {
  display: block;
  height: 100%;
  border-radius: 999px;
  transform-origin: 0 0;
  transition:
    transform 0.9s cubic-bezier(0.2, 0.8, 0.2, 1),
    background-color 0.4s;
}
</style>
