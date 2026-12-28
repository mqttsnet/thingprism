<script setup lang="ts">
import { t } from '@/shared/i18n/text'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { Device } from '../api'
import { awakeText } from '../awake'
import { useDeviceActions } from '../useDeviceActions'

/** Keep a computer awake while a window works on it, and what it does about that now. */
defineProps<{ device: Device; icon?: string; dense?: boolean }>()
const actions = useDeviceActions()
</script>

<template>
  <SettingRow :icon="icon" :title="t('devices.awake.title')" :description="t(`devices.awake.${awakeText(device)}`)" :dense="dense">
    <UiSwitch :model-value="device.keep_awake" :label="t('devices.awake.title')" @update:model-value="(on) => actions.keepAwake(device, on)" />
  </SettingRow>
</template>
