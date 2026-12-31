<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'

import type { Strategy } from '../api'

/** 怎么选账号: which member is used next. */
defineProps<{ disabled?: boolean }>()
const model = defineModel<Strategy>({ required: true })
const ICONS: Record<Strategy, string> = { most: 'most', reset: 'clock', order: 'order', turn: 'turn', weighted: 'sliders' }
</script>

<template>
  <div class="strategies" role="group" :aria-label="t('pools.strategy')">
    <button v-for="(icon, key) in ICONS" :key="key" type="button" :aria-pressed="model === key" :disabled="disabled" @click="model = key">
      <b><Icon :name="icon" :size="16" />{{ t(`pools.strategies.${key}.name`) }}</b>
      <span class="tp-sub">{{ t(`pools.strategies.${key}.hint`) }}</span>
    </button>
  </div>
</template>

<style scoped>
.strategies {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(158px, 1fr));
  gap: 8px;
}

button {
  display: grid;
  gap: 3px;
  align-content: start;
  padding: 11px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  text-align: left;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    border-color 0.16s,
    box-shadow 0.16s;
}

button:not(:disabled):hover {
  border-color: var(--tp-text-faint);
}

button:not(:disabled):active {
  transform: scale(0.985);
  transition-duration: 0.06s;
}

button[aria-pressed='true'] {
  border-color: var(--tp-text);
  box-shadow: inset 0 0 0 1px var(--tp-text);
}

b {
  display: flex;
  gap: 7px;
  align-items: center;
  font-weight: 600;
}
</style>
