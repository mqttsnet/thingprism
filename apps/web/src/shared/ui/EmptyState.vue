<script setup lang="ts">
import Icon from './Icon.vue'

/** Nothing here, and what to do about it. */
defineProps<{ title: string; description?: string; icon?: string; good?: boolean }>()
</script>

<template>
  <div class="empty">
    <span v-if="icon" class="halo" :class="{ good }"><Icon :name="icon" :size="32" /></span>
    <h2>{{ title }}</h2>
    <p v-if="description" class="tp-sub">{{ description }}</p>
    <slot />
  </div>
</template>

<style scoped>
.empty {
  display: grid;
  justify-items: center;
  align-content: center;
  gap: 8px;
  max-width: 380px;
  margin: auto;
  padding: 40px 16px;
  text-align: center;
}

.halo {
  display: grid;
  place-items: center;
  width: 72px;
  height: 72px;
  margin-bottom: 8px;
  border-radius: var(--tp-radius-sheet);
  background: var(--tp-soft);
}

.good {
  background: var(--tp-secondary);
  color: var(--tp-on-primary);
}

h2 {
  font-size: 17px;
  font-weight: 650;
}

.empty :deep(.button) {
  margin-top: 8px;
}
</style>
