<script setup lang="ts">
import { computed } from 'vue'

import { usePools } from '@/features/pools/api'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'

import type { Account } from '../api'
import type { StateContext } from '../state'
import AccountButtons from './AccountButtons.vue'
import AccountName from './AccountName.vue'
import AccountStateText from './AccountStateText.vue'
import PlanCell from './PlanCell.vue'
import ProxyName from './ProxyName.vue'
import QuotaBars from './QuotaBars.vue'

/** One row per account. A row opens its details; the box at its start selects it for the batch bar. */
const props = defineProps<{ accounts: readonly Account[]; context: StateContext; current: string | null }>()
const selected = defineModel<ReadonlySet<string>>('selected', { required: true })
const emit = defineEmits<{ open: [id: string] }>()

const pools = usePools()
const allSelected = computed(() => props.accounts.length > 0 && props.accounts.every((a) => selected.value.has(a.id)))

function toggle(ids: readonly string[], on: boolean) {
  const next = new Set(selected.value)
  for (const id of ids) {
    if (on) next.add(id)
    else next.delete(id)
  }
  selected.value = next
}
</script>

<template>
  <table class="tp-table">
    <thead>
      <tr>
        <th class="cell-lead">
          <input
            type="checkbox"
            class="tp-checkbox"
            :checked="allSelected"
            :aria-label="t('accounts.selectAll')"
            @change="toggle(accounts.map((a) => a.id), !allSelected)"
          />
        </th>
        <th>{{ t('accounts.column.account') }}</th>
        <th class="col-mid">{{ t('accounts.column.plan') }}</th>
        <th>{{ t('accounts.column.quota') }}</th>
        <th class="col-low">{{ t('accounts.column.pool') }}</th>
        <th class="col-low">{{ t('accounts.column.proxy') }}</th>
        <th>{{ t('accounts.column.status') }}</th>
        <th class="col-low">{{ t('accounts.column.lastUsed') }}</th>
        <th><span class="tp-visually-hidden">{{ t('common.more') }}</span></th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="account in accounts"
        :key="account.id"
        class="is-link"
        :class="{ 'is-current': account.id === current }"
        data-testid="account-item"
        @click="emit('open', account.id)"
      >
        <td class="cell-lead" @click.stop>
          <input
            type="checkbox"
            class="tp-checkbox"
            :checked="selected.has(account.id)"
            :aria-label="t('accounts.select', { name: account.name })"
            @change="toggle([account.id], !selected.has(account.id))"
          />
        </td>
        <td class="name">
          <button type="button" class="open" @click.stop="emit('open', account.id)"><AccountName :account="account" /></button>
        </td>
        <td class="col-mid"><PlanCell :account="account" :now="context.now" /></td>
        <td><QuotaBars :account="account" :low-percent="context.lowPercent" :now="context.now" /></td>
        <td class="col-low tp-sub">{{ (account.pool_id && pools.byId.value.get(account.pool_id)?.name) || '—' }}</td>
        <td class="col-low tp-sub proxy"><ProxyName :proxy-id="account.proxy_id" /></td>
        <td><AccountStateText :account="account" :context="context" /></td>
        <td class="col-low tp-sub cell-nowrap">{{ sinceText(account.last_used_at, context.now) }}</td>
        <td class="cell-actions"><AccountButtons :account="account" /></td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.name {
  max-width: 260px;
}

.open {
  display: block;
  max-width: 100%;
}

.proxy {
  max-width: 130px;
}
</style>
