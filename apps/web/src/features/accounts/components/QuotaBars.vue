<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import Meter from '@/shared/ui/Meter.vue'

import type { Account } from '../api'
import { resetText, windowLabel, windowValue } from '../quota'
import { meterColor, tableWindows } from '../state'
import { isAdded } from '../vendors'

/** What is left, one thin bar per window. Unknown is said in words, never drawn as empty. */
const props = defineProps<{ account: Account; lowPercent: number; now: Date }>()

const windows = computed(() => tableWindows(props.account))
</script>

<template>
  <span v-if="account.status === 'needs_login'" class="tp-sub">{{ t('accounts.quotaAfterSignIn') }}</span>
  <span v-else-if="windows.length === 0" class="tp-sub">{{ isAdded(account.provider) ? '—' : t('quota.unknown') }}</span>
  <div v-else class="bars">
    <div v-for="window in windows" :key="window.kind" :title="resetText(window, now)">
      <span>{{ windowLabel(account.provider, window) }}</span>
      <Meter
        :value="window.remaining"
        :label="`${account.name} · ${windowLabel(account.provider, window, 'long')}`"
        :color="meterColor(account, window.remaining ?? null, lowPercent)"
        :height="5"
      />
      <span class="value">{{ windowValue(window) }}</span>
    </div>
  </div>
</template>

<style scoped>
.bars {
  display: grid;
  gap: 5px;
  width: 190px;
}

.bars div {
  display: grid;
  grid-template-columns: minmax(28px, auto) minmax(0, 1fr) minmax(36px, auto);
  align-items: center;
  gap: 8px;
  color: var(--tp-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
</style>
