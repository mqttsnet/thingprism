<script setup lang="ts">
import { ref } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useToolkitApi, useToolkitSources, type ToolkitSource } from '../api'

/** 和谁保持一致: programs whose own skills and servers are shown here and changed with ours. */
const open = defineModel<boolean>('open', { required: true })
const sources = useToolkitSources()
const api = useToolkitApi()

const toggle = (source: ToolkitSource, enabled: boolean) => attempt(api.saveSources([{ id: source.id, enabled }]), t('common.failed'))

const busy = ref(false)
async function sync() {
  busy.value = true
  const answer = await attempt(api.sync(), t('common.failed'))
  busy.value = false
  if (!answer) return
  open.value = false
  const { added, changed } = answer.value
  if (added[0]) toastDone(added.length === 1 ? t('toolkit.foundOne', { name: added[0].name }) : t('toolkit.foundMany', { count: added.length }))
  else toastDone(t(changed ? 'toolkit.synced' : 'toolkit.allSame'))
}

function about(source: ToolkitSource): string {
  if (source.problem) return reasonText(source.problem)
  return source.present ? [source.path, t('toolkit.entries', { count: source.count })].filter(Boolean).join(' · ') : t('toolkit.notHere')
}
</script>

<template>
  <Sheet v-model:open="open" :title="t('toolkit.sources')" :description="t('toolkit.sourcesHint')">
    <SettingRow v-for="source in sources.data.value" :key="source.id" :title="source.name" :description="about(source)">
      <UiSwitch :model-value="source.enabled" :label="source.name" :disabled="!source.present" @update:model-value="(on) => toggle(source, on)" />
    </SettingRow>
    <p class="tp-sub note">{{ t('toolkit.backup') }}</p>
    <template #footer><UiButton kind="primary" wide :loading="busy" @click="sync">{{ t('toolkit.syncNow') }}</UiButton></template>
  </Sheet>
</template>

<style scoped>
.note {
  margin-top: 12px;
}
</style>
