<script setup lang="ts" generic="T extends string">
import Flag from './Flag.vue'
import Icon from './Icon.vue'

/** Filters above a list: a row of pills, the chosen one dark. */
export interface PillOption<V> {
  value: V
  label: string
  icon?: string
  country?: string
  count?: number
}

defineProps<{
  options: readonly PillOption<T>[]
  label: string
  /** Icons and counts only, except the chosen one: for many options. */
  compact?: boolean
  /** Every option keeps its name, however little room there is. */
  names?: boolean
  /** On a phone in one line that can be moved, so that what is filtered keeps the room. */
  line?: boolean
}>()
const model = defineModel<T>({ required: true })
</script>

<template>
  <div class="pills" :class="{ line }" role="group" :aria-label="label">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      :aria-pressed="option.value === model"
      :title="option.icon ? option.label : undefined"
      @click="model = option.value"
    >
      <Icon v-if="option.icon" :name="option.icon" :size="16" />
      <Flag v-if="option.country" :country="option.country" />
      <span :class="{ label: option.icon && !names, 'tp-visually-hidden': compact && option.icon && option.value !== model }">{{ option.label }}</span>
      <span v-if="option.count !== undefined" class="count">{{ option.count }}</span>
    </button>
  </div>
</template>

<style scoped>
.pills {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
}

@media (max-width: 760px) {
  .line {
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
  }

  .line button {
    flex: none;
  }
}

button {
  display: flex;
  align-items: center;
  gap: 6px;
  height: var(--tp-pill-height, 36px);
  padding: 0 11px;
  border-radius: var(--tp-radius);
  color: var(--tp-text-muted);
  font-size: 13px;
  white-space: nowrap;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s,
    color 0.16s;
}

button:hover {
  background: var(--tp-soft);
}

button:active {
  transform: scale(0.965);
  transition-duration: 0.06s;
}

button[aria-pressed='true'] {
  background: var(--tp-text);
  color: var(--tp-surface);
}

.count {
  opacity: 0.6;
  font-variant-numeric: tabular-nums;
}

/* The logo says it when there is little room. */
@container page (max-width: 70rem) {
  .label {
    display: none;
  }
}

@media (max-width: 760px) {
  .label {
    display: none;
  }
}
</style>
