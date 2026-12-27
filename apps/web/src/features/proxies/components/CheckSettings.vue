<script setup lang="ts">
import { computed } from 'vue'

import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import RadioList from '@/shared/ui/RadioList.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useProxyApi, useProxySettings, useQualitySources, type ProxySettings } from '../api'
import { sourceHint } from '../sources'

/** 检测设置: how often, by which site, and when to say something. For all proxies, saved at once. */
const open = defineModel<boolean>('open', { required: true })
const settings = useProxySettings()
const sources = useQualitySources()
const api = useProxyApi()

const INTERVALS = [5, 10, 30, 0] as const
const WARN_BELOW = 60

const save = (fields: Partial<ProxySettings>) => {
  if (settings.data.value) void attempt(api.saveSettings({ ...settings.data.value, ...fields }), t('common.failed'))
}
const interval = computed({ get: () => settings.data.value?.interval_minutes ?? null, set: (v) => v !== null && save({ interval_minutes: v }) })
const source = computed({ get: () => settings.data.value?.quality_source ?? '', set: (quality_source) => save({ quality_source }) })
const warn = computed({ get: () => settings.data.value?.warn_below != null, set: (on) => save({ warn_below: on ? WARN_BELOW : null }) })
</script>

<template>
  <Sheet v-model:open="open" :title="t('proxies.checkSettings')" :description="t('proxies.forAll')">
    <div class="field">
      <span class="label">{{ t('proxies.howOften') }}</span>
      <Segmented
        v-model="interval"
        :label="t('proxies.howOften')"
        :options="INTERVALS.map((count) => ({ value: count, label: count ? t('time.minutes', { count }) : t('proxies.never') }))"
        fill
      />
    </div>
    <RadioList
      v-model="source"
      :label="t('proxies.source')"
      :options="(sources.data.value ?? []).map((s) => ({ value: s.id, label: s.name, hint: sourceHint(s), badge: s.is_default ? t('common.default') : undefined }))"
    />
    <SettingRow :title="t('proxies.warnBelow', { score: settings.data.value?.warn_below ?? WARN_BELOW })" dense class="warn">
      <UiSwitch v-model="warn" :label="t('proxies.warnBelow', { score: WARN_BELOW })" />
    </SettingRow>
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

.warn {
  margin-top: 10px;
}
</style>
