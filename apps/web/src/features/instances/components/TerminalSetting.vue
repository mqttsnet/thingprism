<script setup lang="ts">
import { computed } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useDevices } from '@/features/devices/api'
import { t } from '@/shared/i18n/text'
import SettingRow from '@/shared/ui/SettingRow.vue'
import SelectField from '@/shared/ui/SelectField.vue'

/** 设置 → 通用: which terminal new windows open in, where this computer has several. */
const preferences = usePreferences()
const { here } = useDevices()
const terminals = computed(() => here.value?.terminals ?? [])
const options = computed(() => [{ value: '', label: t('windows.systemTerminal') }, ...terminals.value.map((x) => ({ value: x.id, label: x.name }))])
/** One that is no longer installed counts as none. */
const chosen = computed({
  get: () => (options.value.some((o) => o.value === preferences.terminal) ? preferences.terminal : ''),
  set: (id) => (preferences.terminal = id),
})
</script>

<template>
  <SettingRow v-if="terminals.length > 1" icon="run" :title="t('windows.usualTerminal')">
    <SelectField v-model="chosen" :label="t('windows.usualTerminal')" :options="options" hide-label />
  </SettingRow>
</template>
