<script setup lang="ts">
import Icon from './Icon.vue'

/** Filters the list below as you type. */
defineProps<{ label: string; placeholder: string }>()
const model = defineModel<string>({ required: true })
</script>

<template>
  <label class="search">
    <Icon name="search" :size="16" />
    <input v-model="model" type="search" :aria-label="label" :placeholder="placeholder" autocomplete="off" spellcheck="false" />
  </label>
</template>

<style scoped>
.search {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 190px;
  height: 36px;
  padding: 0 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
  color: var(--tp-text-muted);
}

.search:focus-within {
  box-shadow: 0 0 0 2px var(--tp-secondary);
}

input {
  width: 100%;
  min-width: 0;
  border: 0;
  background: none;
  color: var(--tp-text);
  outline: 0;
}

input::-webkit-search-cancel-button {
  display: none;
}

::placeholder {
  color: var(--tp-text-faint);
}

@media (max-width: 760px) {
  .search {
    width: 100%;
  }
}
</style>
