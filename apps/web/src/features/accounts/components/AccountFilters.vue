<script setup lang="ts">
import { computed } from 'vue'

import { t } from '@/shared/i18n/text'
import PillFilter, { type PillOption } from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'

import type { Account } from '../api'
import type { AccountFilter } from '../filters'
import { needsAttention, type StateContext } from '../state'
import { useVendors, vendorName } from '../vendors'

/** Search, vendors that have accounts, and what needs somebody. Everything else is in AccountMenu. */
const props = defineProps<{ accounts: readonly Account[]; context: StateContext }>()
const filter = defineModel<AccountFilter>({ required: true })

const { vendors } = useVendors()

const vendorOptions = computed<PillOption<string>[]>(() => {
  const counts = new Map<string, number>()
  for (const a of props.accounts) counts.set(a.vendor_id, (counts.get(a.vendor_id) ?? 0) + 1)
  return [
    { value: '', label: t('common.all') },
    ...vendors.value
      .filter((v) => counts.has(v.id))
      .map((v) => ({ value: v.id, label: vendorName(v), icon: v.icon, count: counts.get(v.id) })),
  ]
})
/** With more vendors than this only the chosen one keeps its name. */
const NAMED = 6

const waiting = computed(() => props.accounts.filter((a) => needsAttention(a, props.context)).length)

const vendor = computed({ get: () => filter.value.vendor, set: (value) => (filter.value = { ...filter.value, vendor: value }) })
const query = computed({ get: () => filter.value.query, set: (value) => (filter.value = { ...filter.value, query: value }) })
/** Pressing it again takes the filter off. */
const attention = computed<string>({
  get: () => (filter.value.status === 'attention' ? 'attention' : 'none'),
  set: () => (filter.value = { ...filter.value, status: filter.value.status === 'attention' ? '' : 'attention' }),
})
</script>

<template>
  <div class="filters">
    <SearchField v-model="query" :label="t('accounts.search')" :placeholder="t('accounts.searchHint')" />
    <PillFilter v-if="vendorOptions.length > 2" v-model="vendor" :options="vendorOptions" :label="t('accounts.vendor')" :compact="vendorOptions.length - 1 > NAMED" />
    <span class="tp-spacer" />
    <PillFilter v-if="waiting || attention === 'attention'" v-model="attention" :options="[{ value: 'attention', label: t('accounts.attention'), count: waiting }]" :label="t('accounts.status')" />
  </div>
</template>

<style scoped>
.filters {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0 8px;
}
</style>
