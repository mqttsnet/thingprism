<script setup lang="ts">
/** A platform's one-character mark, optionally with its name. */
defineProps<{ short: string; name?: string; size?: 'small' | 'medium' }>()
</script>

<template>
  <span class="platform" :class="size ?? 'medium'">
    <span class="mark" aria-hidden="true">{{ short }}</span>
    <span v-if="name" class="name">{{ name }}</span>
  </span>
</template>

<style scoped>
.platform {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.mark {
  display: inline-grid;
  flex: none;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--tp-secondary-soft);
  color: var(--tp-secondary);
  font-size: 12px;
  font-weight: 700;
}

.small .mark {
  width: 20px;
  height: 20px;
  font-size: 11px;
}

.name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
