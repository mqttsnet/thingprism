<script setup lang="ts">
import { computed } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'

import type { Days, UsagePoint, Usage } from '../api'
import { columns, providersOf } from '../parts'
import { pointText } from '../texts'

/** Tokens over time, one column for each hour, day or week, split by provider. */
const props = defineProps<{ series: Usage['series']; days: Days }>()
const { providerName } = useVendors()

const providers = computed(() => providersOf(props.series))
const bars = computed(() => columns(props.series, providers.value))
const colorOf = (id: string) => bars.value.flatMap((b) => b.pieces).find((p) => p.provider === id)?.color
/** Every label where they fit, else some of them. */
const MOST_LABELS = 12
const step = computed(() => Math.ceil(props.series.length / MOST_LABELS))

function describe(point: UsagePoint): string {
  const parts = providers.value.filter((id) => point.by_provider[id]).map((id) => `${providerName(id)} ${formatTokens(point.by_provider[id]!)}`)
  return `${pointText(point, props.days)}: ${parts.join(', ') || '0'}`
}
</script>

<template>
  <ol class="chart" :aria-label="t('usage.overTime')">
    <li v-for="bar in bars" :key="bar.key" :title="describe(bar.point)">
      <span class="tp-visually-hidden">{{ describe(bar.point) }}</span>
      <i v-for="piece in bar.pieces" :key="piece.provider" :style="{ height: `${piece.height}%`, background: piece.color }" />
    </li>
  </ol>
  <div class="labels tp-sub" aria-hidden="true">
    <span v-for="(bar, i) in bars" :key="bar.key">{{ i % step === 0 ? pointText(bar.point, days) : '' }}</span>
  </div>
  <ul class="legend">
    <li v-for="id in providers" :key="id" class="tp-sub"><i :style="{ background: colorOf(id) }" />{{ providerName(id) }}</li>
  </ul>
</template>

<style scoped>
.chart {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  height: 150px;
}

.chart li {
  display: flex;
  flex: 1;
  flex-direction: column-reverse;
  justify-content: flex-start;
  overflow: hidden;
  height: 100%;
}

.chart i {
  flex: none;
  box-sizing: border-box;
  border-bottom: 2px solid var(--tp-surface);
  transition: height var(--tp-spring-time) var(--tp-spring);
}

.chart i:first-of-type {
  border-bottom: 0;
}

.chart i:last-child {
  border-radius: var(--tp-radius-s) var(--tp-radius-s) 0 0;
}

.chart li:hover i {
  opacity: 0.85;
}

.labels {
  display: flex;
  gap: 12px;
  margin-top: 6px;
}

.labels span {
  flex: 1;
  overflow: visible;
  text-align: center;
  white-space: nowrap;
}

.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 18px;
  margin-top: 12px;
}

.legend li {
  display: flex;
  align-items: center;
  gap: 7px;
}

.legend i {
  width: 9px;
  height: 9px;
  border-radius: var(--tp-radius-xs);
}
</style>
