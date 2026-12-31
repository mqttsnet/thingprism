<script setup lang="ts">
import Icon from './Icon.vue'
import { provideRow } from './row'

/** One setting: what it is at the left, its control at the right. */
const props = defineProps<{ title: string; description?: string; icon?: string; dense?: boolean }>()
provideRow(() => props.title)
</script>

<template>
  <div class="row" :class="{ dense }">
    <Icon v-if="icon" :name="icon" class="icon" />
    <div class="words">
      <b><slot name="title">{{ title }}</slot></b>
      <p v-if="description || $slots.description" class="tp-sub"><slot name="description">{{ description }}</slot></p>
    </div>
    <slot />
  </div>
</template>

<style scoped>
.row {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 58px;
  border-bottom: 1px solid var(--tp-border);
}

.dense {
  min-height: 48px;
}

.row:last-child {
  border-bottom: 0;
}

.icon {
  color: var(--tp-text-muted);
}

.words {
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 550;
}

.dense b {
  font-weight: 400;
}

/* A wide control goes below its words when both do not fit. */
@media (max-width: 760px) {
  .row {
    flex-wrap: wrap;
    row-gap: 4px;
    padding: 6px 0;
  }

  .words {
    flex-basis: 50%;
  }
}
</style>
