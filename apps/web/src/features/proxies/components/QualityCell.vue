<script setup lang="ts">
import { computed } from 'vue'

import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'

import type { Proxy } from '../api'
import { isWorrying, qualityLevel } from '../state'

/** How clean the address is, and what kind it is. */
const props = defineProps<{ proxy: Proxy }>()
/** Members read what a shared proxy is for them, not how its address is rated: nothing is said then. */
const quality = computed(() => props.proxy.quality)
const level = computed(() => (quality.value?.score == null ? null : qualityLevel(quality.value.score)))
const kind = computed(() => {
  if (props.proxy.state === 'down') return t('proxies.quality.last')
  const { type, native } = quality.value ?? {}
  return [type && t(`proxies.quality.short.${type}`), native != null && t(native ? 'proxies.quality.native' : 'proxies.quality.broadcast')]
    .filter(Boolean)
    .join(' · ')
})
</script>

<template>
  <span v-if="level" class="cell">
    <span class="score">
      <b :class="{ 'tp-warn': isWorrying(level) }">{{ quality?.score }}</b>
      <span class="tp-sub">{{ t(`proxies.quality.level.${level}`) }}</span>
    </span>
    <span class="tp-sub">{{ kind }}</span>
  </span>
  <span v-else-if="quality || proxy.host" class="tp-sub" :title="reasonText(quality?.reason)">{{ t('common.unknown') }}</span>
</template>

<style scoped>
.cell {
  display: grid;
}

.score {
  display: flex;
  align-items: baseline;
  gap: 6px;
}

b {
  font-size: 15px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
</style>
