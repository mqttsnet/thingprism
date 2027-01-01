<script setup lang="ts">
import { t } from '../../../i18n/text'
import Meter from '../../Meter.vue'
import { levelOf } from '../../levels'
import type { CardBlockOf } from '../types'
import CardUntil from './CardUntil.vue'

/** What is left of each limit: a bar, the number, and when it is full again. */
defineProps<{ block: CardBlockOf<'meters'>; name: string }>()
</script>

<template>
  <div class="tp-card-meters">
    <div v-for="meter in block.items" :key="meter.key" :class="levelOf(meter.value, meter.low)" :title="meter.title">
      <div class="line">
        <span class="tp-card-label tp-ellipsis">{{ meter.label }}</span>
        <span class="tp-card-number">{{ meter.text ?? (meter.value === null ? t('common.unknown') : `${meter.value}%`) }}</span>
      </div>
      <Meter :value="meter.value" :label="`${name} · ${meter.label}`" :text="meter.text" :marker="meter.pace" :stale="meter.stale" />
      <CardUntil v-if="meter.until" :at="meter.until" />
      <span v-else class="tp-card-note">{{ meter.note }}</span>
    </div>
  </div>
</template>
