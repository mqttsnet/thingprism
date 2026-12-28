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

/** A pool in the list at the left: what it still has altogether. */
const props = defineProps<{ pool: Pool; current: boolean }>()
const accounts = useAccounts()
const { providerIcon } = useVendors()
const hex = useAccountColors()
const byUse = computed(() => meteredPool(props.pool, accounts.byId.value))
const shares = computed(() => poolShares(props.pool, accounts.byId.value, hex))
</script>

<template>
  <button type="button" class="card" :aria-current="current">
    <span class="head">
      <Icon :name="providerIcon(pool.provider) ?? 'key'" :size="17" />
      <b class="tp-ellipsis">{{ pool.name }}</b>
      <span class="tp-sub tp-number">{{ byUse ? t('quota.metered') : pool.remaining === null ? t('common.unknown') : `${pool.remaining}%` }}</span>
    </span>
    <StackMeter v-if="!byUse" :shares="shares" :label="t('pools.left', { name: pool.name })" />
    <span class="tp-sub">{{ t('accounts.accountsCount', { count: pool.members.length }) }} · {{ t(`pools.use.${pool.use}`) }}</span>
  </button>
</template>

<style scoped>
.card {
  display: grid;
  gap: 9px;
  width: 100%;
  padding: 14px;
  border: 1px solid transparent;
  border-radius: var(--tp-radius-card);
  text-align: left;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s,
    border-color 0.16s;
}

.card:hover {
  background: var(--tp-soft);
}

.card:active {
  transform: scale(0.985);
  transition-duration: 0.06s;
}

.card[aria-current='true'] {
  border-color: var(--tp-border);
  background: var(--tp-soft);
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
</style>
