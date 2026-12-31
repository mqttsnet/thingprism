<script setup lang="ts">
import { computed, ref } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { useUsage, type Days } from '@/features/usage/api'
import { useTokensToday } from '@/features/usage/today'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { untilText } from '@/shared/lib/time'
import StackMeter from '@/shared/ui/StackMeter.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Pool } from '../api'
import { memberLoadShares, meteredPool, poolShares } from '../members'

/** What the pool has left, whom it will use next and why. */
const props = defineProps<{ pool: Pool; now: Date; editable: boolean }>()
const emit = defineEmits<{ unpin: [] }>()

const accounts = useAccounts()
const hex = useAccountColors()
const byUse = computed(() => meteredPool(props.pool, accounts.byId.value))
const today = useTokensToday(byUse)
const used = computed(() => props.pool.members.reduce((sum, m) => sum + (today(accounts.byId.value.get(m.account_id)!) ?? 0), 0))
const shares = computed(() => poolShares(props.pool, accounts.byId.value, hex))
const nameOf = (id: string | null) => (id ? (accounts.byId.value.get(id)?.name ?? '…') : '')
const why = computed(() => (byUse.value && props.pool.next_reason?.code === 'quota_unknown_used' ? '' : reasonText(props.pool.next_reason)))
const next = computed(() => nameOf(props.pool.next_account_id))
const back = computed(() => {
  const { earliest_return_at: at, earliest_return_account_id: id } = props.pool
  return at ? t('pools.back', { when: untilText(at, props.now), name: nameOf(id) }) : ''
})
const readyMain = computed(() => props.pool.members.filter((m) => !m.backup && m.state !== 'skipped').length)
const readyBackup = computed(() => props.pool.members.filter((m) => m.backup && m.state !== 'skipped').length)
const skippedCount = computed(() => props.pool.members.filter((m) => m.state === 'skipped').length)
const weekUsage = useUsage(ref<Days>(7), undefined, computed(() => props.pool.members.length >= 2))
const loadShares = computed(() =>
  memberLoadShares(props.pool, weekUsage.data.value?.by_account ?? [], accounts.byId.value, hex),
)
</script>

<template>
  <section class="summary-card">
    <div class="summary">
      <p class="number">
        <template v-if="byUse">{{ formatTokens(used) }}</template>
        <template v-else-if="pool.remaining !== null">{{ pool.remaining }}<small>%</small></template>
        <template v-else>{{ t('common.unknown') }}</template>
      </p>
      <p class="tp-sub words">
        {{ t(byUse ? 'quota.meteredToday' : 'pools.together') }} ·
        <template v-if="next">
          {{ t(pool.use === 'gateway' ? 'pools.usesNow' : 'pools.usesNext') }}
          <b class="tp-strong">{{ next }}</b>
          <template v-if="why"> · {{ why }}</template>
        </template>
        <template v-else>{{ reasonText(pool.next_reason) || t('pools.nobody') }}<template v-if="back"> · {{ back }}</template></template>
      </p>
      <div v-if="pool.members.length" class="pills">
        <span v-if="readyMain" class="pill pill-ok">{{ t('pools.pillReady', { count: readyMain }) }}</span>
        <span v-if="readyBackup" class="pill pill-backup">{{ t('pools.pillBackup', { count: readyBackup }) }}</span>
        <span v-if="skippedCount" class="pill pill-warn">{{ t('pools.pillSkipped', { count: skippedCount }) }}</span>
      </div>
      <UiButton v-if="pool.pinned_account_id && editable" kind="link" @click="emit('unpin')">{{ t('pools.unpin') }}</UiButton>
    </div>
    <p v-for="other in pool.for_models" :key="other.model" class="tp-sub other" :title="reasonText(other.reason) || undefined">
      {{ other.account_id ? t('pools.modelUses', { model: other.model, name: nameOf(other.account_id) }) : t('pools.modelNobody', { model: other.model }) }}
    </p>
    <StackMeter v-if="!byUse" :shares="shares" :label="t('pools.left', { name: pool.name })" :height="14" />
    <div v-if="pool.members.length >= 2 && loadShares.shares.length" class="load-share">
      <div class="load-head">
        <span class="tp-sub">{{ t('pools.loadShareTitle') }}</span>
        <span class="tp-sub tp-number">{{ formatTokens(loadShares.totalTokens) }} · {{ t('pools.loadShareRequests', { count: loadShares.totalRequests }) }}</span>
      </div>
      <StackMeter :shares="loadShares.shares" :label="t('pools.loadShareTitle')" :height="7" />
      <div class="legend">
        <span v-for="item in loadShares.items.slice(0, 5)" :key="item.id" class="legend-item tp-sub">
          <i class="swatch" :style="{ background: item.color }" />
          <span class="tp-ellipsis">{{ item.name }}</span>
          <b class="tp-number">{{ item.pct }}%</b>
        </span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.summary-card {
  display: grid;
  gap: 12px;
  margin: 10px 0 14px;
  padding: 16px 18px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
}

.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 6px 14px;
}

.other {
  margin: -4px 0 0;
}

.number {
  font-size: 40px;
  font-weight: 660;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.04em;
  line-height: 1;
}

small {
  margin-left: 1px;
  color: var(--tp-text-muted);
  font-size: 18px;
  font-weight: 500;
}

.words {
  flex: 1;
  min-width: 200px;
}

.pills {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pill {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 550;
}

.pill-ok {
  background: color-mix(in srgb, var(--tp-success) 13%, transparent);
  color: var(--tp-success);
}

.pill-backup {
  background: color-mix(in srgb, var(--tp-secondary) 13%, transparent);
  color: var(--tp-secondary);
}

.pill-warn {
  background: color-mix(in srgb, var(--tp-warning) 16%, transparent);
  color: var(--tp-warning);
}

.load-share {
  display: grid;
  gap: 6px;
  padding-top: 10px;
  border-top: 1px solid var(--tp-border);
}

.load-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 12px;
}

.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 12px;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 180px;
}

.legend-item b {
  color: var(--tp-text);
  font-weight: 600;
}

.swatch {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
</style>
