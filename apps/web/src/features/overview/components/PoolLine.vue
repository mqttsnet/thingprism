<script setup lang="ts">
import { computed } from 'vue'

import { useAccounts, type Account } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { meteredPool, poolShares } from '@/features/pools/members'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Icon from '@/shared/ui/Icon.vue'
import StackMeter from '@/shared/ui/StackMeter.vue'

import type { PoolRow } from '../rows'
import RowFrame from './RowFrame.vue'

/** A pool: which of its accounts it uses now, and what they have left together. */
const props = defineProps<{ row: PoolRow; /** Tokens since midnight, of all its accounts. */ today: (account: Account) => number | undefined }>()
const emit = defineEmits<{ act: [] }>()

const workspaceId = useWorkspaceId()
const accounts = useAccounts()
const hex = useAccountColors()
const pool = computed(() => props.row.pool)
const shares = computed(() => poolShares(pool.value, accounts.byId.value, hex))
const byUse = computed(() => meteredPool(pool.value, accounts.byId.value))
const value = computed(() => {
  if (!byUse.value) return pool.value.remaining === null ? t('common.unknown') : `${pool.value.remaining}%`
  return formatTokens(pool.value.members.reduce((sum, m) => sum + (props.today(accounts.byId.value.get(m.account_id)!) ?? 0), 0))
})
const detail = computed(() =>
  props.row.users.length && props.row.current
    ? t('overview.uses', { name: props.row.current.name })
    : t('overview.poolSize', { count: pool.value.members.length }),
)
const action = computed(() => {
  if (pool.value.provider) return { icon: 'play', label: t('overview.start', { name: pool.value.name }) }
  if (pool.value.use === 'gateway') return { icon: 'gate', label: t('overview.quickStart.openGateway') }
  return undefined
})
</script>

<template>
  <RowFrame
    :flow="row.key"
    :to="{ name: 'pools', params: { workspaceId }, query: { id: pool.id } }"
    :name="pool.name"
    :value="value"
    :action="action"
    @act="emit('act')"
  >
    <template #sign><Icon name="pool" :size="16" /></template>
    {{ detail }}
    <template #meter><span v-if="byUse" class="tp-sub by-use" :title="t('quota.meteredHint')">{{ t('quota.meteredToday') }}</span><StackMeter v-else :shares="shares" :label="t('overview.left', { name: pool.name })" :height="5" /></template>
  </RowFrame>
</template>

<style scoped>
.by-use {
  font-size: 12px;
  text-align: right;
}
</style>
