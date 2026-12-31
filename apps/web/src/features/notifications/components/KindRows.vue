<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { Category, CategoryPreference } from '../api'
import { SIGNS } from '../faces'

/** Kinds of notifications, each with a switch for every way it can reach the reader. A press on one shows how it looks. */
defineProps<{ kinds: readonly (CategoryPreference & { hint: string })[]; mail: boolean }>()
const emit = defineEmits<{ change: [key: Category, way: Way, on: boolean]; look: [key: Category] }>()

type Way = 'banner' | 'sound' | 'email'
</script>

<template>
  <div class="kinds" :class="{ mail }" role="table">
    <div class="head tp-sub" role="row">
      <span role="columnheader" class="tp-visually-hidden">{{ t('notifications.settings.kind') }}</span>
      <span role="columnheader">{{ t('notifications.settings.banner') }}</span>
      <span role="columnheader">{{ t('notifications.settings.sound') }}</span>
      <span v-if="mail" role="columnheader">{{ t('notifications.settings.email') }}</span>
    </div>
    <div v-for="kind in kinds" :key="kind.key" class="kind" role="row" :data-kind="kind.key">
      <div role="rowheader">
        <button type="button" class="what" :title="t('notifications.settings.look')" @click="emit('look', kind.key)">
          <span class="sign" :class="SIGNS[kind.key].tint"><Icon :name="SIGNS[kind.key].icon" :size="17" /></span>
          <span class="words">
            <b>{{ t(`notifications.categories.${kind.key}.label`) }}</b>
            <span class="tp-sub">{{ kind.hint }}</span>
          </span>
        </button>
      </div>
      <span v-for="way in ['banner', 'sound', ...(mail ? ['email'] : [])] as Way[]" :key="way" role="cell">
        <UiSwitch
          v-if="kind[way] !== null"
          :model-value="kind[way]"
          :label="t('notifications.settings.way', { kind: t(`notifications.categories.${kind.key}.label`), way: t(`notifications.settings.${way}`) })"
          @update:model-value="(on) => emit('change', kind.key, way, on)"
        />
      </span>
    </div>
  </div>
</template>

<style scoped>
.head,
.kind {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 52px 52px;
  align-items: center;
  gap: 8px;
}

.mail :is(.head, .kind) {
  grid-template-columns: minmax(0, 1fr) 52px 52px 52px;
}

.head {
  justify-items: center;
}

.head > :nth-child(2) {
  grid-column: 2;
}

.kind {
  min-height: 56px;
  border-bottom: 1px solid var(--tp-border);
}

.kind:last-child {
  border-bottom: 0;
}

.kind > [role='cell'] {
  justify-self: center;
}

.what {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-width: 0;
  margin: 3px 0;
  padding: 8px;
  border-radius: var(--tp-radius);
  transition: background-color 0.16s;
}

.what:hover {
  background: var(--tp-soft);
}

.what:active {
  background: var(--tp-soft-strong);
}

.words {
  display: grid;
  min-width: 0;
}

.sign {
  display: grid;
  flex: none;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: var(--tp-radius-m);
  color: var(--tp-knob);
}

.wait {
  background: var(--tp-tint-wait);
}

.good {
  background: var(--tp-tint-good);
}

.bad {
  background: var(--tp-tint-bad);
}

.info {
  background: var(--tp-tint-info);
}

b {
  font-weight: 550;
}
</style>
