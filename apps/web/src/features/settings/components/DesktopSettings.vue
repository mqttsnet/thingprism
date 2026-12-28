<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { autostart, tray } from '@/shared/native/desktop'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

/** What the desktop app does with the computer. A setting the app cannot read is not shown. */
const startsWithSystem = ref<boolean | null>(null)
const staysInTray = ref<boolean | null>(null)

onMounted(async () => {
  startsWithSystem.value = await autostart.read().catch(() => null)
  staysInTray.value = await tray.read().catch(() => null)
})

async function setAutostart(on: boolean) {
  if (await attempt(autostart.write(on), t('common.failed'))) startsWithSystem.value = on
}

async function setTray(on: boolean) {
  if (await attempt(tray.write(on), t('common.failed'))) staysInTray.value = on
}
</script>

<template>
  <SettingRow v-if="startsWithSystem !== null" icon="power" :title="t('settings.autostart')">
    <UiSwitch :model-value="startsWithSystem" :label="t('settings.autostart')" @update:model-value="setAutostart" />
  </SettingRow>
  <SettingRow v-if="staysInTray !== null" icon="dockdown" :title="t('settings.tray')">
    <UiSwitch :model-value="staysInTray" :label="t('settings.tray')" @update:model-value="setTray" />
  </SettingRow>
</template>
