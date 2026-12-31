<script setup lang="ts">
import { useRowName } from './row'

/** On or off, at once. `label` names it when the words beside it are not its label. */
defineProps<{ label: string; disabled?: boolean }>()
const model = defineModel<boolean>({ required: true })
const { named } = useRowName()
</script>

<template>
  <button
    type="button"
    class="switch"
    role="switch"
    :aria-checked="model"
    :aria-label="named(label)"
    :disabled="disabled"
    @click.stop="model = !model"
  />
</template>

<style scoped>
.switch {
  position: relative;
  flex: none;
  width: 42px;
  height: 25px;
  border-radius: 999px;
  background: var(--tp-soft-strong);
  transition: background-color 0.15s;
}

.switch::after {
  content: '';
  position: absolute;
  top: 3px;
  left: 3px;
  width: 19px;
  height: 19px;
  border-radius: 999px;
  background: var(--tp-knob);
  box-shadow: 0 1px 3px rgb(0 0 0 / 0.25);
  transition:
    translate var(--tp-fling-time) var(--tp-fling),
    width 0.12s;
}

.switch[aria-checked='true'] {
  background: var(--tp-secondary);
}

.switch[aria-checked='true']::after {
  translate: 17px 0;
}

/* The knob stretches towards where it will go. */
.switch:active:not(:disabled)::after {
  width: 23px;
}

.switch[aria-checked='true']:active:not(:disabled)::after {
  translate: 13px 0;
}

.switch:disabled {
  opacity: 0.45;
}
</style>
