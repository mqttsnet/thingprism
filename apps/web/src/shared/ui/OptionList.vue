<script setup lang="ts" generic="V extends string">
import type { Option } from './dialogs'
import Flag from './Flag.vue'
import Icon from './Icon.vue'

/** Large rows to pick one from; the pick is the action. */
defineProps<{ options: readonly Option<V>[]; label: string }>()
const emit = defineEmits<{ choose: [value: V] }>()
</script>

<template>
  <ul class="options" :aria-label="label">
    <li v-for="option in options" :key="option.value">
      <button type="button" :aria-current="option.chosen || undefined" @click="emit('choose', option.value)">
        <Flag v-if="option.country" :country="option.country" />
        <Icon v-else-if="option.icon" :name="option.icon" />
        <span class="words">
          <b>{{ option.label }}</b>
          <span v-if="option.hint" class="tp-sub">{{ option.hint }}</span>
        </span>
        <Icon v-if="option.chosen" name="check" :size="16" />
      </button>
    </li>
  </ul>
</template>

<style scoped>
.options {
  display: grid;
  gap: 8px;
  margin-top: 16px;
}

button {
  display: flex;
  align-items: center;
  gap: 13px;
  width: 100%;
  padding: 12px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

button:hover {
  background: var(--tp-soft-strong);
}

button:active {
  transform: scale(0.985);
  transition-duration: 0.06s;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}
</style>
