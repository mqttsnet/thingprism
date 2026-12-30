<script setup lang="ts">
import { computed } from 'vue'

import { useTokensToday } from '@/features/usage/today'
import { t } from '@/shared/i18n/text'
import { reasonText } from '@/shared/i18n/reasons'
import { formatTokens } from '@/shared/lib/format'
import { sinceText, untilText } from '@/shared/lib/time'
import Meter from '@/shared/ui/Meter.vue'

import type { Account } from '../../api'
import { expectedRemaining, extraText, isQuotaHint, isStaleQuota, metered, paceOf, paceText, resetText, windowLabel } from '../../quota'
import { meterColor, tableWindows, type StateContext } from '../../state'
import { isAdded } from '../../vendors'

/** What is left, in large numbers: the first thing people open an account for. */
const props = defineProps<{ account: Account; context: StateContext }>()
const windows = computed(() => tableWindows(props.account))
const byUse = computed(() => metered(props.account))
const today = useTokensToday(byUse)
const extra = computed(() => extraText(props.account))
const stale = computed(() => isStaleQuota(props.account.quota))
</script>

<template>
  <div v-if="account.status === 'needs_login'" class="expired">
    <b class="tp-strong">{{ t('accounts.drawer.expiredTitle') }}</b>
    <p class="tp-sub">{{ t('accounts.drawer.expiredHint') }}</p>
  </div>
  <template v-else>
    <div v-if="windows.length" class="windows" :class="{ single: windows.length === 1 }">
      <div v-for="window in windows" :key="window.kind">
        <span class="tp-sub">{{ windowLabel(account.provider, window, 'long') }}</span>
        <p class="number">
          <template v-if="window.amount">{{ window.amount }}</template>
          <template v-else-if="window.remaining != null">{{ window.remaining }}<small>%</small></template>
          <template v-else>{{ t('common.unknown') }}</template>
        </p>
        <Meter
          :value="window.remaining"
          :label="windowLabel(account.provider, window, 'long')"
          :color="meterColor(account, window.remaining ?? null, context.lowPercent)"
          :marker="expectedRemaining(window, context.now)"
          :stale="stale"
        />
        <span class="tp-sub tp-number">
          {{ resetText(window, context.now) }}
          <template v-if="paceText(window, context.now)">
            <template v-if="resetText(window, context.now)"> · </template>
            <span :class="{ 'tp-warn': paceOf(window, context.now)?.kind === 'fast' }">{{ paceText(window, context.now) }}</span>
          </template>
        </span>
      </div>
    </div>
    <div v-else-if="byUse" class="windows single" :title="t('quota.meteredHint')">
      <div>
        <span class="tp-sub">{{ t('quota.meteredToday') }}</span>
        <p class="number">{{ formatTokens(today(account) ?? 0) }}</p>
      </div>
    </div>
    <p v-else class="tp-sub none">{{ t(isAdded(account.provider) ? 'customTool.noQuota' : 'quota.unknown') }}</p>
    <p v-for="model in account.resting_models" :key="model.model" class="tp-sub note" :title="reasonText(model.reason) || undefined">
      {{ t('accounts.drawer.restingModel', { model: model.model, when: untilText(model.until, context.now) }) }}
    </p>
    <p v-if="extra || account.quota?.error || account.quota?.stale" class="tp-sub note">
      <span v-if="extra">{{ extra }}</span>
      <span v-if="account.quota?.error" :class="{ 'tp-warn': !isQuotaHint(account.quota.error) }">{{ reasonText(account.quota.error) }}</span>
      <span v-if="account.quota?.stale && account.quota.observed_at">
        {{ t('accounts.drawer.readAt', { when: sinceText(account.quota.observed_at, context.now) }) }}
      </span>
    </p>
  </template>
</template>

<style scoped>
.expired {
  margin-bottom: 22px;
  padding: 16px;
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

.windows {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 22px;
  margin-bottom: 22px;
}

.single {
  grid-template-columns: 1fr;
}

.number {
  margin-bottom: 8px;
  font-size: 32px;
  font-weight: 640;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.035em;
  line-height: 1.15;
}

small {
  margin-left: 2px;
  color: var(--tp-text-muted);
  font-size: 19px;
  font-weight: 500;
  letter-spacing: 0;
}

.windows .tp-sub:last-child {
  display: block;
  margin-top: 6px;
}

.none {
  margin-bottom: 18px;
}

.note {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin: -10px 0 20px;
}
</style>
