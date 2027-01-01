<script setup lang="ts">
import { computed } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useAccountColors } from '@/features/accounts/colors'
import { useTokensToday } from '@/features/usage/today'
import { useWorkspaceId } from '@/shared/api/workspace'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { untilText } from '@/shared/lib/time'
import StackMeter from '@/shared/ui/StackMeter.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Pool } from '../api'
import { meteredPool, poolShares, resettable } from '../members'

/** What the pool has left, whom it will use next and why. */
const props = defineProps<{ pool: Pool; now: Date; editable: boolean }>()
const emit = defineEmits<{ unpin: [] }>()

const workspaceId = useWorkspaceId()
const accounts = useAccounts()
const hex = useAccountColors()
const byUse = computed(() => meteredPool(props.pool, accounts.byId.value))
const today = useTokensToday(byUse)
const used = computed(() => props.pool.members.reduce((sum, m) => sum + (today(accounts.byId.value.get(m.account_id)!) ?? 0), 0))
const shares = computed(() => poolShares(props.pool, accounts.byId.value, hex))
const canReset = computed(() => resettable(props.pool, accounts.byId.value))
const nameOf = (id: string | null) => (id ? (accounts.byId.value.get(id)?.name ?? '…') : '')
const why = computed(() => (byUse.value && props.pool.next_reason?.code === 'quota_unknown_used' ? '' : reasonText(props.pool.next_reason)))
const next = computed(() => nameOf(props.pool.next_account_id))
const back = computed(() => {
  const { earliest_return_at: at, earliest_return_account_id: id } = props.pool
  return at ? t('pools.back', { when: untilText(at, props.now), name: nameOf(id) }) : ''
})
</script>

<template>
  <section class="left">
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
      <UiButton v-if="pool.pinned_account_id && editable" kind="link" @click="emit('unpin')">{{ t('pools.unpin') }}</UiButton>
    </div>
    <p v-for="one in canReset" :key="one.id" class="tp-sub other">
      <RouterLink :to="{ name: 'accounts', params: { workspaceId }, query: { id: one.id } }">{{ t('pools.canReset', one) }}</RouterLink>
    </p>
    <p v-for="other in pool.for_models" :key="other.model" class="tp-sub other" :title="reasonText(other.reason) || undefined">
      {{ other.account_id ? t('pools.modelUses', { model: other.model, name: nameOf(other.account_id) }) : t('pools.modelNobody', { model: other.model }) }}
    </p>
    <StackMeter v-if="!byUse" :shares="shares" :label="t('pools.left', { name: pool.name })" :height="14" />
  </section>
</template>

<style scoped>
.left {
  display: grid;
  gap: 12px;
  margin: 10px 0 14px;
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

.other a {
  color: inherit;
  text-underline-offset: 3px;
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
</style>
