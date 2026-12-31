<script setup lang="ts" generic="T extends string | number">
import { computed, ref, watch } from 'vue'

import Icon from './Icon.vue'

/** A choice of two to five, with a thumb that slides to the chosen one. Arrow keys move the choice. */
export interface SegmentOption<V> {
  value: V
  label: string
  /** Shown instead of the label, which then names the button. */
  icon?: string
  disabled?: boolean
}

const props = defineProps<{ options: readonly SegmentOption<T>[]; label: string; fill?: boolean }>()
const model = defineModel<T | null>({ required: true })

const index = computed(() => props.options.findIndex((o) => o.value === model.value))

/** More than fit on a phone scroll sideways; the chosen one is in sight. */
const box = ref<HTMLElement | null>(null)
const PEEK = 40
watch(
  [box, index],
  () => {
    const chosen = box.value?.querySelectorAll('button')[index.value]
    if (box.value && chosen && box.value.scrollWidth > box.value.clientWidth) box.value.scrollLeft = chosen.offsetLeft - PEEK
  },
  { flush: 'post' },
)

function onKey(event: KeyboardEvent) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key]
  if (!step) return
  event.preventDefault()
  const count = props.options.length
  for (let i = 1; i <= count; i++) {
    const at = (Math.max(0, index.value) + step * i + count * i) % count
    const option = props.options[at]
    if (option && !option.disabled) {
      model.value = option.value
      ;(event.currentTarget as HTMLElement).querySelectorAll('button')[at]?.focus()
      return
    }
  }
}
</script>

<template>
  <div
    ref="box"
    class="segmented"
    :class="{ fill, none: index < 0 }"
    role="radiogroup"
    :aria-label="label"
    :style="{ '--count': options.length, '--index': Math.max(0, index) }"
    @keydown="onKey"
  >
    <button
      v-for="(option, i) in options"
      :key="option.value"
      type="button"
      role="radio"
      :aria-checked="option.value === model"
      :aria-label="option.icon ? option.label : undefined"
      :title="option.icon ? option.label : undefined"
      :disabled="option.disabled"
      :tabindex="i === Math.max(0, index) ? 0 : -1"
      :class="{ compact: option.icon }"
      @click="model = option.value"
    >
      <Icon v-if="option.icon" :name="option.icon" :size="16" />
      <template v-else>{{ option.label }}</template>
    </button>
  </div>
</template>

<style scoped>
.segmented {
  position: relative;
  isolation: isolate;
  display: inline-grid;
  grid-auto-flow: column;
  grid-auto-columns: 1fr;
  padding: 3px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.fill {
  display: grid;
}

.segmented::before {
  content: '';
  position: absolute;
  z-index: -1;
  top: 3px;
  bottom: 3px;
  left: 3px;
  width: calc((100% - 6px) / var(--count));
  border-radius: var(--tp-radius-m);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
  transform: translateX(calc(100% * var(--index)));
  transition: transform var(--tp-spring-time) var(--tp-spring);
}

[data-theme='dark'] .segmented::before {
  background: var(--tp-soft-strong);
}

.none::before {
  opacity: 0;
}

button {
  display: grid;
  place-items: center;
  min-width: 42px;
  height: 32px;
  padding: 0 12px;
  border-radius: var(--tp-radius-m);
  color: var(--tp-text-muted);
  white-space: nowrap;
  transition: color 0.16s;
}

.compact {
  min-width: 36px;
  padding: 0 8px;
}

button:hover:not(:disabled),
button[aria-checked='true'] {
  color: var(--tp-text);
}

button:disabled {
  opacity: 0.4;
}

/* Each as wide as its word: on a narrow screen equal ones would run into each other. */
@media (max-width: 760px) {
  .segmented {
    grid-auto-columns: auto;
    overflow-x: auto;
    max-width: 100%;
    scrollbar-width: none;
  }

  .fill {
    grid-auto-columns: minmax(max-content, 1fr);
  }

  .segmented::before {
    display: none;
  }

  button[aria-checked='true'] {
    background: var(--tp-surface);
    box-shadow: var(--tp-raised-shadow);
  }

  [data-theme='dark'] button[aria-checked='true'] {
    background: var(--tp-soft-strong);
  }
}
</style>
