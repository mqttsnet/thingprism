<script setup lang="ts">
import { computed } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import PillFilter, { type PillOption } from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import ViewToggle from '@/shared/ui/ViewToggle.vue'

import type { Account } from '../api'
import { isCooling, type AccountFilter, type AccountSort, type AccountStatusFilter } from '../filters'
import { needsAttention, type StateContext } from '../state'
import { useVendors, vendorName } from '../vendors'

/** Search, vendors, dynamic status/tag pills (only shown when relevant), persistent sort and view toggle. */
const props = defineProps<{
  accounts: readonly Account[]
  context: StateContext
  shownCount: number
  selectedCount: number
}>()
const filter = defineModel<AccountFilter>({ required: true })
const emit = defineEmits<{ toggleAll: [] }>()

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

const tagOptions = computed<PillOption<string>[]>(() => {
  const counts = new Map<string, number>()
  for (const a of props.accounts) {
    for (const tag of a.tags) counts.set(tag, (counts.get(tag) ?? 0) + 1)
  }
  if (!counts.size) return []
  return [
    { value: '', label: t('common.all') },
    ...[...counts.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .map(([tag, count]) => ({ value: tag, label: tag, count })),
  ]
})

const waiting = computed(() => props.accounts.filter((a) => needsAttention(a, props.context)).length)
const cooling = computed(() => props.accounts.filter((a) => isCooling(a, props.context.now)).length)
const unpooled = computed(() => props.accounts.filter((a) => a.pool_id === null && a.status !== 'paused').length)
const paused = computed(() => props.accounts.filter((a) => a.status === 'paused').length)
const hasPooled = computed(() => props.accounts.some((a) => a.pool_id !== null))

const statusOptions = computed<PillOption<string>[]>(() => {
  const list: PillOption<string>[] = []
  if (waiting.value > 0 || filter.value.status === 'attention') list.push({ value: 'attention', label: t('accounts.attention'), count: waiting.value })
  if (cooling.value > 0 || filter.value.status === 'cooling') list.push({ value: 'cooling', label: t('accounts.cooling'), count: cooling.value })
  if ((hasPooled.value && unpooled.value > 0) || filter.value.status === 'unpooled') {
    list.push({ value: 'unpooled', label: t('accounts.unpooled'), count: unpooled.value })
  }
  if (paused.value > 0 || filter.value.status === 'paused') list.push({ value: 'paused', label: t('accounts.paused'), count: paused.value })
  return list
})

const sortOptions = computed<PillOption<AccountSort>[]>(() => [
  { value: 'default', label: t('accounts.sort.default') },
  { value: 'quota_desc', label: t('accounts.sort.quota_desc') },
  { value: 'reset_asc', label: t('accounts.sort.reset_asc') },
  { value: 'attention_first', label: t('accounts.sort.attention_first') },
  { value: 'recent', label: t('accounts.sort.recent') },
])

const vendor = computed({ get: () => filter.value.vendor, set: (value) => (filter.value = { ...filter.value, vendor: value }) })
const tag = computed({ get: () => filter.value.tag, set: (value) => (filter.value = { ...filter.value, tag: value }) })
const query = computed({ get: () => filter.value.query, set: (value) => (filter.value = { ...filter.value, query: value }) })
/** Pressing the chosen one again takes the filter off. */
const status = computed<string>({
  get: () => filter.value.status || 'none',
  set: (value) => {
    const next = value as AccountStatusFilter
    filter.value = { ...filter.value, status: filter.value.status === next ? '' : next }
  },
})
const allSelected = computed(() => props.shownCount > 0 && props.selectedCount === props.shownCount)
</script>

<template>
  <div class="filters">
    <SearchField v-model="query" :label="t('accounts.search')" :placeholder="t('accounts.searchHint')" />
    <PillFilter v-if="vendorOptions.length > 2" v-model="vendor" :options="vendorOptions" :label="t('accounts.vendor')" :compact="vendorOptions.length - 1 > NAMED" />
    <PillFilter v-if="statusOptions.length" v-model="status" :options="statusOptions" :label="t('accounts.status')" />
    <PillFilter v-if="tagOptions.length" v-model="tag" :options="tagOptions" :label="t('accounts.tag')" compact />
    <span class="tp-spacer" />
    <PillFilter v-model="preferences.accountsSort" :options="sortOptions" :label="t('accounts.sort.name')" compact />
    <UiButton
      v-if="preferences.accountsView === 'cards' && shownCount > 1"
      kind="link"
      @click="emit('toggleAll')"
    >
      {{ t(allSelected ? 'accounts.clearSelection' : 'accounts.selectAll') }}
    </UiButton>
    <ViewToggle v-model="preferences.accountsView" />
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
