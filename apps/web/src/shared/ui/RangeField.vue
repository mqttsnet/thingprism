<script setup lang="ts">
/** A number chosen with a slider. The text beside it follows while it moves; `commit` comes at the end. */
withDefaults(defineProps<{ label: string; min?: number; max?: number; step?: number; disabled?: boolean }>(), { min: 0, max: 100, step: 5 })
const model = defineModel<number>({ required: true })
const emit = defineEmits<{ commit: [value: number] }>()

const valueOf = (event: Event) => Number((event.target as HTMLInputElement).value)
</script>

<template>
  <input
    type="range"
    :aria-label="label"
    :min="min"
    :max="max"
    :step="step"
    :value="model"
    :disabled="disabled"
    @input="model = valueOf($event)"
    @change="emit('commit', valueOf($event))"
  />
</template>

<style scoped>
/* Drawn here: with a light accent browsers choose a black track, even on a light page. */
input {
  --done: calc((v-bind(model) - v-bind(min)) / (v-bind(max) - v-bind(min)) * 100%);

  width: 170px;
  max-width: 100%;
  height: 28px;
  background: none;
  cursor: pointer;
  appearance: none;
}

input::-webkit-slider-runnable-track {
  height: 5px;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--tp-secondary) var(--done), var(--tp-track) var(--done));
}

input::-moz-range-track {
  height: 5px;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--tp-secondary) var(--done), var(--tp-track) var(--done));
}

input::-webkit-slider-thumb {
  width: 18px;
  height: 18px;
  margin-top: -6.5px;
  border: 0;
  border-radius: 50%;
  background: var(--tp-knob);
  box-shadow:
    0 0 0 1px var(--tp-border),
    0 1px 4px rgb(0 0 0 / 0.25);
  transition: transform var(--tp-spring-time) var(--tp-spring);
  appearance: none;
}

input::-moz-range-thumb {
  width: 18px;
  height: 18px;
  border: 0;
  border-radius: 50%;
  background: var(--tp-knob);
  box-shadow:
    0 0 0 1px var(--tp-border),
    0 1px 4px rgb(0 0 0 / 0.25);
}

input:active::-webkit-slider-thumb {
  transform: scale(1.12);
}

input:disabled {
  opacity: 0.5;
  cursor: default;
}
</style>
