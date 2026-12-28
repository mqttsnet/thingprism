<script setup lang="ts">
import { computed } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import PillFilter, { type PillOption } from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import Segmented from '@/shared/ui/Segmented.vue'

import type { Account } from '../api'
import type { AccountFilter } from '../filters'
import { needsAttention, type StateContext } from '../state'
import { useVendors, vendorName } from '../vendors'

/** Search, vendors that have accounts, what needs somebody, and rows or cards. */
const props = defineProps<{ accounts: readonly Account[]; context: StateContext }>()
const filter = defineModel<AccountFilter>({ required: true })

const preferences = usePreferences()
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
/** Pressing the chosen one again takes the filter off. */
const status = computed<string>({
  get: () => filter.value.status || 'none',
  set: (value) => {
    const next = value as AccountFilter['status']
    filter.value = { ...filter.value, status: filter.value.status === next ? '' : next }
  },
})
</script>

<template>
  <div class="filters">
    <SearchField v-model="query" :label="t('accounts.search')" :placeholder="t('accounts.searchHint')" />
    <PillFilter v-model="vendor" :options="vendorOptions" :label="t('accounts.vendor')" :compact="vendorOptions.length - 1 > NAMED" />
    <span class="tp-spacer" />
    <PillFilter
      v-model="status"
      :options="[
        { value: 'attention', label: t('accounts.attention'), count: waiting },
        { value: 'paused', label: t('accounts.paused') },
      ]"
      :label="t('accounts.status')"
    />
    <Segmented
      v-model="preferences.accountsView"
      :label="t('accounts.view')"
      :options="[
        { value: 'rows', label: t('accounts.rows'), icon: 'rows' },
        { value: 'cards', label: t('accounts.cards'), icon: 'cards' },
      ]"
    />
  </div>
</template>

<style scoped>
.filters {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 14px 0 8px;
}
</style>
