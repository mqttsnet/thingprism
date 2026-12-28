<script setup lang="ts">
import { computed } from 'vue'

import { useSession } from '@/app/auth/session'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { confirm } from '@/shared/ui/dialogs'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useLogApi, useLogSettings, type LogSettings } from '../api'
import { mayReadTechnical } from '../tabs'

/** How long the log is kept, how much goes into it, and emptying it. */
const open = defineModel<boolean>('open', { required: true })
const settings = useLogSettings()
const api = useLogApi()
const session = useSession()

const KEEP = [7, 30, 90]
const save = (fields: Partial<LogSettings>) => {
  if (settings.data.value) void attempt(api.saveSettings({ ...settings.data.value, ...fields }), t('common.failed'))
}
const days = computed({ get: () => settings.data.value?.keep_days ?? null, set: (keep_days) => keep_days && save({ keep_days }) })
const detailed = computed({ get: () => settings.data.value?.technical === 'detailed', set: (on) => save({ technical: on ? 'detailed' : 'normal' }) })

async function clear() {
  const sure = await confirm({ title: t('logs.clearTitle'), description: t('logs.clearHint'), action: t('logs.clear') })
  if (sure && (await attempt(api.clear(), t('common.failed')))) toastDone(t('logs.cleared'))
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('logs.settings')" :description="t('logs.settingsHint')">
    <div class="field">
      <span class="label">{{ t('logs.keep') }}</span>
      <Segmented v-model="days" :label="t('logs.keep')" :options="KEEP.map((count) => ({ value: count, label: t('logs.days', { count }) }))" fill />
    </div>
    <SettingRow v-if="mayReadTechnical(session.user?.platform_role)" :title="t('logs.detailed')" :description="t('logs.detailedHint')" class="gap"><UiSwitch v-model="detailed" :label="t('logs.detailed')" /></SettingRow>
    <SettingRow :title="t('logs.clearRun')" :description="t('logs.clearRunHint')"><UiButton size="s" @click="clear">{{ t('logs.clear') }}</UiButton></SettingRow>
    <template #footer><UiButton kind="primary" wide @click="open = false">{{ t('common.done') }}</UiButton></template>
  </Sheet>
</template>

<style scoped>
.field {
  display: grid;
  gap: 6px;
  margin-top: 14px;
}

.label {
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.gap {
  margin-top: 10px;
}
</style>
