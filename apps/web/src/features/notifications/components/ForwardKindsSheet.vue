<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { Category } from '../api'
import { placeName, type ForwardTarget } from '../forwards'
import { CATEGORY_ICONS } from '../levels'

/** What is forwarded to one place. Every switch counts at once. */
const props = defineProps<{ place: ForwardTarget | undefined; kinds: readonly Category[] }>()
const emit = defineEmits<{ close: []; change: [kinds: Category[]] }>()

const open = computed({ get: () => !!props.place, set: () => emit('close') })
const chosen = computed(() => new Set(props.place?.categories))

function toggle(kind: Category, on: boolean) {
  const next = new Set(chosen.value)
  if (on) next.add(kind)
  else next.delete(kind)
  emit('change', [...next])
}
</script>

<template>
  <Sheet v-model:open="open" :title="place ? t('notifications.forward.kindsTitle', { place: placeName(place.place) }) : ''">
    <SettingRow v-for="kind in kinds" :key="kind" :title="t(`notifications.categories.${kind}.label`)" :icon="CATEGORY_ICONS[kind]" dense>
      <UiSwitch :model-value="chosen.has(kind)" :label="t(`notifications.categories.${kind}.label`)" @update:model-value="(on) => toggle(kind, on)" />
    </SettingRow>
  </Sheet>
</template>
