<script setup lang="ts">
import Icon from './Icon.vue'

/** Something on the page that needs an answer, with the button that answers it at the right. */
defineProps<{ icon?: string }>()
</script>

<template>
  <div class="banner">
    <Icon v-if="icon" :name="icon" />
    <p><slot /></p>
    <slot name="action" />
  </div>
</template>

<style scoped>
.banner {
  --tp-inset: var(--tp-surface);

  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 54px;
  padding: 8px 10px 8px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

p {
  flex: 1;
  min-width: 0;
}

p :deep(b) {
  font-weight: 600;
}

p :deep(b + .tp-sub) {
  margin-left: 6px;
}
</style>
