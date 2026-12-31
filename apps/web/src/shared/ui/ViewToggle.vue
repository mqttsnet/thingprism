<script setup lang="ts">
import { t } from '../i18n/text'
import Segmented from './Segmented.vue'

/** Unified card / list view switcher used across main data pages (cards first). */
export type DataViewMode = 'cards' | 'rows'

const model = defineModel<DataViewMode>({ required: true })
</script>

<template>
  <Segmented
    v-model="model"
    :label="t('ui.viewMode')"
    :options="[
      { value: 'cards', label: t('ui.cards'), icon: 'cards' },
      { value: 'rows', label: t('ui.rows'), icon: 'rows' },
    ]"
  />
</template>
