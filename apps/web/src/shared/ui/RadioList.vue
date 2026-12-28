<script setup lang="ts" generic="V extends string">
import { useId } from 'vue'

import Icon from './Icon.vue'

/** A choice where each answer needs a sentence: how to sign in, which site checks addresses. */
export interface RadioOption<T> {
  value: T
  label: string
  hint?: string
  icon?: string
  badge?: string
}

const props = defineProps<{ options: readonly RadioOption<V>[]; label: string; hideLabel?: boolean }>()
const model = defineModel<V>({ required: true })
const id = useId()

function onKey(event: KeyboardEvent) {
  const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key]
  if (!step) return
  event.preventDefault()
  const count = props.options.length
  const at = (props.options.findIndex((o) => o.value === model.value) + step + count) % count
  model.value = props.options[at]!.value
  ;(event.currentTarget as HTMLElement).querySelectorAll('button')[at]?.focus()
}
</script>

<template>
  <div class="field">
    <span :id="id" class="label" :class="{ 'tp-visually-hidden': hideLabel }">{{ label }}</span>
    <div class="list" role="radiogroup" :aria-labelledby="id" @keydown="onKey">
      <button
        v-for="option in options"
        :key="option.value"
        type="button"
        role="radio"
        :aria-checked="option.value === model"
        :tabindex="option.value === model ? 0 : -1"
        @click="model = option.value"
      >
        <Icon v-if="option.icon" :name="option.icon" />
        <span class="words">
          <b>{{ option.label }} <em v-if="option.badge">{{ option.badge }}</em></b>
          <span v-if="option.hint" class="tp-sub">{{ option.hint }}</span>
        </span>
        <Icon v-if="option.value === model" name="check" :size="16" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.field {
  margin-top: 14px;
}

.label {
  display: block;
  margin-bottom: 5px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.list {
  display: grid;
  gap: 6px;
}

button {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 48px;
  padding: 6px 14px;
  border: 1px solid transparent;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s,
    border-color 0.16s;
}

button:hover {
  background: var(--tp-soft-strong);
}

button:active {
  transform: scale(0.985);
  transition-duration: 0.06s;
}

button[aria-checked='true'] {
  border-color: var(--tp-text);
  background: var(--tp-surface);
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  font-weight: 600;
}

em {
  margin-left: 4px;
  padding: 1px 7px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft-strong);
  color: var(--tp-text-muted);
  font-size: 11.5px;
  font-style: normal;
  font-weight: 400;
}
</style>
