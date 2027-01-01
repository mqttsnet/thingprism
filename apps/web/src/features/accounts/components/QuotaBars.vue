<script setup lang="ts">
import { computed } from 'vue'

import { useTokensToday } from '@/features/usage/today'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import Meter from '@/shared/ui/Meter.vue'

import type { Account, QuotaWindow } from '../api'
import { expectedRemaining, isAmount, isStaleQuota, metered, paceText, resetText, windowLabel, windowValue } from '../quota'
import { meterColor, tableWindows } from '../state'
import { isAdded } from '../vendors'

/** What is left, one thin bar per window. Unknown is said in words, never drawn as empty. */
const props = defineProps<{ account: Account; lowPercent: number; now: Date }>()

const windows = computed(() => tableWindows(props.account))
const byUse = computed(() => metered(props.account))
const today = useTokensToday(byUse)
const stale = computed(() => isStaleQuota(props.account.quota))

function tip(window: QuotaWindow): string {
  const read = props.account.kind === 'api' && props.account.quota?.observed_at
  const when = read ? t('accounts.drawer.readAt', { when: sinceText(read, props.now) }) : ''
  return [resetText(window, props.now), paceText(window, props.now), when, stale.value ? t('quota.staleHint') : '']
    .filter(Boolean)
    .join(' · ')
}
</script>

<template>
  <span v-if="account.status === 'needs_login'" class="tp-sub">{{ t('accounts.quotaAfterSignIn') }}</span>
  <span v-else-if="byUse" class="by-use" :title="t('quota.meteredHint')"><span>{{ t('quota.meteredToday') }}</span><span>{{ formatTokens(today(account) ?? 0) }}</span></span>
  <span v-else-if="windows.length === 0" class="tp-sub">{{ isAdded(account.provider) ? '—' : t('quota.unknown') }}</span>
  <div v-else class="bars">
    <div v-for="window in windows" :key="window.kind" :title="tip(window)">
      <span>{{ windowLabel(account.provider, window) }}</span>
      <span v-if="isAmount(window)" />
      <Meter
        v-else
        :value="window.remaining"
        :label="`${account.name} · ${windowLabel(account.provider, window, 'long')}`"
        :color="meterColor(account, window.remaining ?? null, lowPercent)"
        :marker="expectedRemaining(window, now)"
        :stale="stale"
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

.by-use {
  display: flex;
  justify-content: space-between;
  width: 190px;
  color: var(--tp-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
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
