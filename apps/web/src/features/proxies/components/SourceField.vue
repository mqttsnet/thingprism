<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import SelectField from '@/shared/ui/SelectField.vue'

import { useProxySettings, useQualitySources } from '../api'
import { sourceHint } from '../sources'

/** Which site looks at a new address; empty is the one chosen for all. */
const model = defineModel<string>({ required: true })
const sources = useQualitySources()
const settings = useProxySettings()

const chosen = computed(() => settings.data.value?.quality_source)
const options = computed(() =>
  (sources.data.value ?? []).map((s) => ({
    value: s.id === chosen.value ? '' : s.id,
    label: `${s.id === chosen.value ? t('proxies.sourceDefault', { name: s.name }) : s.name} · ${sourceHint(s)}`,
  })),
)
</script>

<template>
  <SelectField v-if="options.length" v-model="model" :label="t('proxies.source')" :options="options" />
</template>
