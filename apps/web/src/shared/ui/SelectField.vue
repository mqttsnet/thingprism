<script setup lang="ts">
import { useId } from 'vue'

import { t } from '../i18n/text'

/** The system's own select: right on every platform, on a phone and with a screen reader. */
export interface SelectOption {
  value: string
  label: string
  disabled?: boolean
}

defineProps<{ label: string; hideLabel?: boolean; options: readonly SelectOption[]; empty?: string; hint?: string; disabled?: boolean }>()
const model = defineModel<string>({ required: true })
const id = useId()
</script>

<template>
  <div class="field">
    <label :for="id" :class="{ 'tp-visually-hidden': hideLabel }">{{ label }}</label>
    <select :id="id" v-model="model" :disabled="disabled || options.length === 0">
      <option v-if="options.length === 0" value="">{{ empty ?? t('ui.nothingToChoose') }}</option>
      <option v-for="option in options" :key="option.value" :value="option.value" :disabled="option.disabled">{{ option.label }}</option>
    </select>
    <p v-if="hint" class="tp-sub">{{ hint }}</p>
  </div>
</template>

<style scoped>
.field {
  min-width: 0;
  margin-top: 14px;
}

label {
  display: block;
  margin-bottom: 5px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

select {
  width: 100%;
  height: 42px;
  padding: 0 10px;
  border: 1px solid transparent;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  text-overflow: ellipsis;
}

select:focus {
  border-color: var(--tp-focus);
  box-shadow: 0 0 0 1px var(--tp-focus);
  outline: none;
}

select:disabled {
  opacity: 0.6;
}

p {
  margin-top: 6px;
}
</style>
