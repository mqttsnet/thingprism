<script setup lang="ts">
import { computed } from 'vue'

import { t } from '../../../i18n/text'
import type { CardBlockOf } from '../types'

/** One number that matters, and how it came about: amounts of the last days, or the last checks (0: failed). */
const props = defineProps<{ block: CardBlockOf<'figure'> }>()

const SHOWN = 12
const SLOW_MS = 250

const bars = computed(() => {
  const values = (props.block.trend ?? []).slice(-SHOWN)
  const top = Math.max(...values, 1)
  const checks = props.block.trendKind === 'checks'
  return values.map((value) => ({
    state: !checks ? '' : value === 0 ? 'failed' : value > SLOW_MS ? 'slow' : '',
    height: checks && value === 0 ? 100 : Math.max(10, Math.round((value / top) * 100)),
  }))
})
const summary = computed(() => {
  if (props.block.trendKind !== 'checks') return undefined
  const failed = bars.value.filter((b) => b.state === 'failed').length
  return failed ? t('ui.checksFailed', { total: bars.value.length, failed }) : t('ui.checksFine', { count: bars.value.length })
})
</script>

<template>
  <div class="tp-card-figure" :title="block.title">
    <div :class="{ warn: block.warn }">
      <span class="tp-card-label">{{ block.label }}</span>
      <span class="tp-card-number">{{ block.value }}<span v-if="block.unit" class="unit">{{ block.unit }}</span></span>
    </div>
    <span v-if="bars.length > 1" class="tp-card-trend" role="img" :aria-label="summary" :aria-hidden="!summary || undefined" :title="summary">
      <i v-for="(bar, n) in bars" :key="n" :class="bar.state" :style="{ height: `${bar.height}%` }" />
    </span>
  </div>
</template>
