<script setup lang="ts">
import { ref } from 'vue'

import { t } from '../i18n/text'
import Icon from './Icon.vue'

/** Filters the list or card grid below as you type, with one-click clear and readable placeholder hint. */
defineProps<{ label: string; placeholder: string; hint?: string }>()
const model = defineModel<string>({ required: true })
const input = ref<HTMLInputElement | null>(null)

function clear() {
  model.value = ''
  input.value?.focus()
}
</script>

<template>
  <label class="search" :title="hint || placeholder">
    <Icon name="search" :size="16" class="lead" />
    <input
      ref="input"
      v-model="model"
      type="search"
      :aria-label="label"
      :placeholder="placeholder"
      autocomplete="off"
      spellcheck="false"
    />
    <button v-if="model" type="button" class="clear" :aria-label="t('ui.clearSearch')" @click.prevent="clear">
      <Icon name="x" :size="14" />
    </button>
  </label>
</template>

<style scoped>
.search {
  display: flex;
  align-items: center;
  gap: 8px;
  width: clamp(210px, 24vw, 280px);
  height: 36px;
  padding: 0 8px 0 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  color: var(--tp-text-muted);
  transition:
    border-color 0.16s,
    box-shadow 0.16s,
    background-color 0.16s;
}

.search:hover {
  border-color: var(--tp-text-faint);
}

.search:focus-within {
  border-color: var(--tp-focus);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--tp-focus) 24%, transparent);
}

.lead {
  flex: none;
}

input {
  width: 100%;
  min-width: 0;
  border: 0;
  background: none;
  color: var(--tp-text);
  font-size: 13.5px;
  outline: 0;
}

input::-webkit-search-cancel-button {
  display: none;
}

::placeholder {
  color: var(--tp-text-faint);
}

.clear {
  display: grid;
  flex: none;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  color: var(--tp-text-muted);
  cursor: pointer;
  transition:
    background-color 0.14s,
    color 0.14s;
}

.clear:hover {
  background: var(--tp-soft-strong);
  color: var(--tp-text);
}

@media (max-width: 760px) {
  .search {
    width: 100%;
  }
}
</style>
