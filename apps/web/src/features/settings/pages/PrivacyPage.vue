<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { appLock, identityCheck, type AppLock, type IdentityCheck } from '@/shared/native/desktop'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

/** What other people near the screen can see. */
const preferences = usePreferences()
const identity = ref<IdentityCheck>({ available: false, name: null })
const name = computed(() => identity.value.name ?? t('settings.systemPassword'))
const lock = ref<AppLock | null>(null)

async function lockAway(on: boolean) {
  if (await attempt(appLock.write(on, t('settings.lockAwayStop')), t('common.failed'))) lock.value = await appLock.read()
}

onMounted(async () => {
  lock.value = await appLock.read().catch(() => null)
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
      :title="t('settings.confirmIdentity', { name })"
      :description="t('settings.confirmIdentityHint')"
    >
      <UiSwitch v-model="preferences.confirmIdentity" :label="t('settings.confirmIdentityHint')" />
    </SettingRow>
    <SettingRow v-if="lock?.available" icon="lock" :title="t('settings.lockAway')" :description="t('settings.lockAwayHint', { name })" data-testid="lock-away">
      <UiSwitch :model-value="lock.on" :label="t('settings.lockAway')" @update:model-value="lockAway" />
    </SettingRow>
    <SettingRow icon="chart" :title="t('settings.noTracking')" :description="t('settings.noTrackingHint')" />
  </div>
</template>

<style scoped>
.rows {
  max-width: 640px;
}
</style>
