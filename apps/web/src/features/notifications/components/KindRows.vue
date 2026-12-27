<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { Category, CategoryPreference } from '../api'
import { CATEGORY_ICONS } from '../levels'

/** Kinds of notifications, each with a switch for every way it can reach the reader. */
defineProps<{ kinds: readonly (CategoryPreference & { hint: string })[]; mail: boolean }>()
const emit = defineEmits<{ change: [key: Category, way: Way, on: boolean] }>()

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
      <div role="rowheader" class="what">
        <Icon :name="CATEGORY_ICONS[kind.key]" class="icon" />
        <span>
          <b>{{ t(`notifications.categories.${kind.key}.label`) }}</b>
          <span class="tp-sub">{{ kind.hint }}</span>
        </span>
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
  gap: 14px;
  min-width: 0;
  text-align: left;
}

.what > span {
  display: grid;
}

.icon {
  color: var(--tp-text-muted);
}

b {
  font-weight: 550;
}
</style>
