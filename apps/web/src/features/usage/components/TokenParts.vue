<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import StackMeter from '@/shared/ui/StackMeter.vue'

import type { TokenCount } from '../api'
import { PARTS, partShares } from '../parts'

/** One bar for the whole, and what each part of it is. */
const props = defineProps<{ total: TokenCount }>()
const shares = computed(() => partShares(props.total, (part) => `${t(`usage.part.${part}`)} ${formatTokens(props.total[part])}`))
</script>

<template>
  <StackMeter :shares="shares" :label="t('usage.parts')" :height="12" />
  <ul>
    <li v-for="{ key, color } in PARTS" :key="key" :title="t(`usage.hint.${key}`)">
      <i :style="{ background: color }" />
      <span class="tp-sub">{{ t(`usage.part.${key}`) }}</span>
      <b>{{ formatTokens(total[key]) }}</b>
      <span v-if="key === 'output' && total.reasoning" class="tp-sub">{{ t('usage.thinking', { tokens: formatTokens(total.reasoning) }) }}</span>
    </li>
  </ul>
</template>

<style scoped>
ul {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 26px;
  margin: 12px 0 22px;
}

li {
  display: flex;
  align-items: center;
  gap: 7px;
}

i {
  width: 9px;
  height: 9px;
  border-radius: var(--tp-radius-xs);
}

b {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
</style>
