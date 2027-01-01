<script setup lang="ts">
import { t } from '../../../i18n/text'
import { levelOf } from '../levels'
import type { CardBlockOf, CardMeter } from '../types'
import CardUntil from './CardUntil.vue'

/** What is left of each limit: a bar, the number, and when it is full again. */
defineProps<{ block: CardBlockOf<'meters'>; name: string }>()

const width = (value: number) => `${Math.min(100, Math.max(0, value))}%`
/** A meter must have a value; without one it is a picture of not knowing. */
const spoken = (meter: CardMeter, name: string) =>
  meter.value === null
    ? { role: 'img', 'aria-label': `${name} · ${meter.label}: ${t('common.unknown')}` }
    : { role: 'meter', 'aria-label': `${name} · ${meter.label}`, 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': meter.value, 'aria-valuetext': meter.text ?? `${meter.value}%` }
</script>

<template>
  <div class="tp-card-meters">
    <div v-for="meter in block.items" :key="meter.key" :class="levelOf(meter.value, meter.low)" :title="meter.title">
      <div class="line">
        <span class="tp-card-label tp-ellipsis">{{ meter.label }}</span>
        <span class="tp-card-number">{{ meter.text ?? (meter.value === null ? t('common.unknown') : `${meter.value}%`) }}</span>
      </div>
      <span class="tp-card-bar" :class="{ unknown: meter.value === null, stale: meter.stale }" v-bind="spoken(meter, name)">
        <i v-if="meter.value !== null" :style="{ width: width(meter.value) }" />
        <u v-if="meter.value !== null && meter.pace && meter.pace > 2 && meter.pace < 98" :style="{ left: width(meter.pace) }" />
      </span>
      <CardUntil v-if="meter.until" :at="meter.until" />
      <span v-else class="tp-card-note">{{ meter.note }}</span>
    </div>
  </div>
</template>
