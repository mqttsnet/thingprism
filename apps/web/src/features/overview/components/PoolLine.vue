<script setup lang="ts">
import { computed } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { poolShares } from '@/features/pools/members'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import StackMeter from '@/shared/ui/StackMeter.vue'

import type { PoolRow } from '../rows'
import RowFrame from './RowFrame.vue'

/** A pool: which of its accounts it uses now, and what they have left together. */
const props = defineProps<{ row: PoolRow }>()
const emit = defineEmits<{ act: [] }>()

const workspaceId = useWorkspaceId()
const accounts = useAccounts()
const hex = useAccountColors()
const pool = computed(() => props.row.pool)
const shares = computed(() => poolShares(pool.value, accounts.byId.value, hex))
const detail = computed(() =>
  props.row.users.length && props.row.current
    ? t('overview.uses', { name: props.row.current.name })
    : t('overview.poolSize', { count: pool.value.members.length }),
)
</script>

<template>
  <RowFrame
    :flow="row.key"
    :to="{ name: 'pools', params: { workspaceId }, query: { id: pool.id } }"
    :name="pool.name"
    :value="pool.remaining === null ? t('common.unknown') : `${pool.remaining}%`"
    :action="pool.provider ? { icon: 'play', label: t('overview.start', { name: pool.name }) } : undefined"
    @act="emit('act')"
  >
    <template #sign><Icon name="pool" :size="16" /></template>
    {{ detail }}
    <template #meter><StackMeter :shares="shares" :label="t('overview.left', { name: pool.name })" :height="5" /></template>
  </RowFrame>
</template>
