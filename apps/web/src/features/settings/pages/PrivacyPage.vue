<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import { identityCheck, type IdentityCheck } from '@/shared/native/desktop'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

/** What other people near the screen can see. */
const preferences = usePreferences()
const identity = ref<IdentityCheck>({ available: false, name: null })
onMounted(async () => {
  identity.value = await identityCheck().catch(() => ({ available: false, name: null }))
})
</script>

<template>
  <div class="rows">
    <SettingRow icon="eyeoff" :title="t('settings.hideEmails')" :description="t('settings.hideEmailsHint')">
      <UiSwitch v-model="preferences.hideEmails" :label="t('settings.hideEmails')" />
    </SettingRow>
    <SettingRow
      v-if="identity.available"
      icon="finger"
      :title="t('settings.confirmIdentity', { name: identity.name ?? t('settings.systemPassword') })"
      :description="t('settings.confirmIdentityHint')"
    >
      <UiSwitch v-model="preferences.confirmIdentity" :label="t('settings.confirmIdentityHint')" />
    </SettingRow>
    <SettingRow icon="lock" :title="t('settings.noTracking')" :description="t('settings.noTrackingHint')" />
  </div>
</template>

<style scoped>
.rows {
  max-width: 640px;
}
</style>
