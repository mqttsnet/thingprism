<script setup lang="ts" generic="V extends string">
import { computed, ref } from 'vue'

import { t } from '../i18n/text'
import type { Option } from './dialogs'
import Flag from './Flag.vue'
import Icon from './Icon.vue'
import SearchField from './SearchField.vue'

/** Large rows to pick one from; wraps long text in full and adds search when many choices exist. */
const props = defineProps<{ options: readonly Option<V>[]; label: string }>()
const emit = defineEmits<{ choose: [value: V] }>()

const query = ref('')
const shown = computed(() => {
  const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return props.options
  return props.options.filter((o) => {
    const hay = `${o.label} ${o.hint ?? ''} ${o.value}`.toLowerCase()
    return words.every((w) => hay.includes(w))
  })
})
</script>

<template>
  <SearchField
    v-if="options.length >= 8"
    v-model="query"
    :label="t('ui.searchOptions')"
    :placeholder="t('ui.searchOptions')"
    class="search"
  />
  <ul v-if="shown.length" class="options" :aria-label="label">
    <li v-for="(option, index) in shown" :key="option.value">
      <p v-if="option.group && option.group !== shown[index - 1]?.group" class="group">{{ option.group }}</p>
      <button type="button" :aria-current="option.chosen || undefined" @click="emit('choose', option.value)">
        <Flag v-if="option.country" :country="option.country" />
        <Icon v-else-if="option.icon" :name="option.icon" />
        <span class="words">
          <b>{{ option.label }}</b>
          <span v-if="option.hint" class="tp-sub">{{ option.hint }}</span>
        </span>
        <Icon v-if="option.chosen" name="check" :size="16" class="tick" />
      </button>
    </li>
  </ul>
  <p v-else class="tp-sub empty">{{ t('ui.noMatchingOptions') }}</p>
</template>

<style scoped>
.search {
  width: 100%;
  margin-top: 14px;
}

.group {
  margin: 6px 0 8px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.options {
  display: grid;
  gap: 8px;
  margin-top: 14px;
}

button {
  display: flex;
  align-items: center;
  gap: 13px;
  width: 100%;
  padding: 12px 14px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
  text-align: left;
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
  gap: 2px;
}

b {
  font-weight: 600;
  overflow-wrap: anywhere;
}

.words .tp-sub {
  overflow-wrap: anywhere;
}

.tick {
  flex: none;
  color: var(--tp-secondary);
}

.empty {
  margin-top: 16px;
  text-align: center;
}
</style>
