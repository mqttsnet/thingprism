<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'

import type { BoardItem } from '../../content'
import Curve from '../Curve.vue'
import { tokenParts } from '../figures'
import { useBoardView } from '../view'

/** What was used today, and when. */
defineProps<{ item: BoardItem }>()
const { view } = useBoardView()

const tokens = computed(() => view.value.content.tokens)
const today = computed(() => (tokens.value ? tokenParts(tokens.value.today) : { value: '—', unit: '' }))
const bars = computed(() => {
  const { hours, hour } = tokens.value ?? { hours: [], hour: -1 }
  const most = Math.max(...hours, 1)
  // A little for every hour, so that the day can be read off them.
  return Array.from({ length: 24 }, (_, i) => ({ now: i === hour, height: Math.max(0.04, (hours[i] ?? 0) / most) }))
})
</script>

<template>
  <p class="heading">
    {{ t('board.tokensToday') }}
    <b v-if="item.size !== 's' && tokens && tokens.minute !== null" class="right">{{ t('board.perMinute', { value: formatTokens(tokens.minute) }) }}</b>
  </p>
  <p class="big">{{ today.value }}<em>{{ today.unit }}</em></p>
  <Curve v-if="item.size === 's'" :values="tokens?.hours.slice(0, tokens.hour + 1) ?? []" color="var(--tp-board-curve)" />
  <div v-else class="hours" aria-hidden="true"><i v-for="(bar, i) in bars" :key="i" :class="{ now: bar.now }" :style="{ transform: `scaleY(${bar.height})` }" /></div>
</template>
