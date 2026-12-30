<script setup lang="ts">
import { computed } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import StackMeter from '@/shared/ui/StackMeter.vue'

import type { Pool } from '../api'
import { meteredPool, poolShares } from '../members'

/** A pool in the list at the left: remaining quota, member health summary and active highlight. */
const props = defineProps<{ pool: Pool; current: boolean; pinned?: boolean }>()
const accounts = useAccounts()
const { providerIcon } = useVendors()
const hex = useAccountColors()
const byUse = computed(() => meteredPool(props.pool, accounts.byId.value))
const shares = computed(() => poolShares(props.pool, accounts.byId.value, hex))
const skippedCount = computed(() => props.pool.members.filter((m) => m.state === 'skipped').length)
const readyCount = computed(() => props.pool.members.length - skippedCount.value)
</script>

<template>
  <button type="button" class="card" :aria-current="current">
    <span class="head">
      <Icon :name="providerIcon(pool.provider) ?? 'key'" :size="17" />
      <b class="tp-ellipsis">{{ pool.name }}</b>
      <Icon v-if="pinned" name="pin" :size="13" class="pin-mark" />
      <span class="tp-sub tp-number pct">{{ byUse ? t('quota.metered') : pool.remaining === null ? t('common.unknown') : `${pool.remaining}%` }}</span>
    </span>
    <StackMeter v-if="!byUse" :shares="shares" :label="t('pools.left', { name: pool.name })" />
    <span class="meta">
      <span class="tp-sub">{{ t('accounts.accountsCount', { count: pool.members.length }) }} · {{ t(`pools.use.${pool.use}`) }}</span>
      <span v-if="pool.members.length && skippedCount > 0" class="health">
        <span class="badge-ok">{{ t('pools.cardReady', { count: readyCount }) }}</span>
        <span class="badge-warn">{{ t('pools.cardSkipped', { count: skippedCount }) }}</span>
      </span>
    </span>
  </button>
</template>

<style scoped>
.card {
  display: grid;
  gap: 9px;
  width: 100%;
  padding: 13px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  text-align: left;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s,
    border-color 0.16s,
    box-shadow 0.16s;
}

.card:hover {
  border-color: var(--tp-text-faint);
}

.card:active {
  transform: scale(0.985);
  transition-duration: 0.06s;
}

.card[aria-current='true'] {
  border-color: var(--tp-secondary);
  box-shadow: var(--tp-raised-shadow);
}

.head {
  display: flex;
  align-items: center;
  gap: 8px;
}

b {
  flex: 1;
  font-weight: 600;
}

.pct {
  font-weight: 600;
}

.pin-mark {
  flex: none;
  color: var(--tp-secondary);
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 12px;
}

.health {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.badge-ok,
.badge-warn {
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 550;
}

.badge-ok {
  background: color-mix(in srgb, var(--tp-success) 12%, transparent);
  color: var(--tp-success);
}

.badge-warn {
  background: color-mix(in srgb, var(--tp-warning) 15%, transparent);
  color: var(--tp-warning);
}
</style>
