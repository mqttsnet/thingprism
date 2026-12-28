<script setup lang="ts" generic="V extends string">
/** A few drawn choices side by side (themes, colours, layouts); arrow keys move between them. */
export interface DrawnChoice<T> {
  value: T
  label: string
}

const props = defineProps<{
  options: readonly DrawnChoice<V>[]
  label: string
  /** Names stand under the drawings; without it they are tooltips. */
  named?: boolean
}>()
const model = defineModel<V>({ required: true })
defineSlots<{ default(props: { option: DrawnChoice<V> }): unknown }>()

function onKey(event: KeyboardEvent) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key]
  if (!step) return
  event.preventDefault()
  const count = props.options.length
  const at = (props.options.findIndex((o) => o.value === model.value) + step + count) % count
  model.value = props.options[at]!.value
  ;(event.currentTarget as HTMLElement).querySelectorAll('button')[at]?.focus()
}
</script>

<template>
  <div class="choices" role="radiogroup" :aria-label="label" @keydown="onKey">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      role="radio"
      :aria-checked="option.value === model"
      :aria-label="named ? undefined : option.label"
      :title="named ? undefined : option.label"
      :tabindex="option.value === model ? 0 : -1"
      @click="model = option.value"
    >
      <span class="drawing"><slot :option="option" /></span>
      <span v-if="named">{{ option.label }}</span>
    </button>
  </div>
</template>

<style scoped>
.choices {
  display: flex;
  gap: 10px;
}

button {
  display: grid;
  gap: 8px;
  justify-items: center;
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

button:focus-visible {
  outline: none;
}

.drawing {
  display: grid;
  width: 100%;
  border-radius: var(--tp-radius-m);
  outline: 2px solid transparent;
  outline-offset: 2px;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    outline-color 0.16s;
}

button:active .drawing {
  transform: scale(0.95);
  transition-duration: 0.06s;
}

button[aria-checked='true'] {
  color: var(--tp-text);
  font-weight: 600;
}

button[aria-checked='true'] .drawing {
  outline-color: var(--tp-secondary);
}

/* The chosen one has a ring already: the focus is a second one around it. */
button:focus-visible .drawing {
  outline-color: var(--tp-focus);
  box-shadow: 0 0 0 6px color-mix(in srgb, var(--tp-focus) 35%, transparent);
}
</style>
