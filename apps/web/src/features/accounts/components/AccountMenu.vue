<script setup lang="ts">
import { computed } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import FilterMenu, { type FilterGroup } from '@/shared/ui/FilterMenu.vue'
import { viewGroup } from '@/shared/ui/listView'
import type { PillOption } from '@/shared/ui/PillFilter.vue'

import type { Account } from '../api'
import { isCooling, type AccountFilter, type AccountSort, type AccountStatusFilter } from '../filters'
import type { StateContext } from '../state'

/** Cards or rows, the order, tags, and the states somebody rarely looks for: only those there are. */
const props = defineProps<{ accounts: readonly Account[]; context: StateContext }>()
const filter = defineModel<AccountFilter>({ required: true })
const preferences = usePreferences()
const SORTS: readonly AccountSort[] = ['default', 'quota_desc', 'reset_asc', 'attention_first', 'recent']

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

const cooling = computed(() => props.accounts.filter((a) => isCooling(a, props.context.now)).length)
const unpooled = computed(() => props.accounts.filter((a) => a.pool_id === null && a.status !== 'paused').length)
const paused = computed(() => props.accounts.filter((a) => a.status === 'paused').length)
const hasPooled = computed(() => props.accounts.some((a) => a.pool_id !== null))

const groups = computed<FilterGroup[]>(() => {
  const states: [AccountStatusFilter, number][] = [
    ['cooling', cooling.value],
    ['unpooled', hasPooled.value ? unpooled.value : 0],
    ['paused', paused.value],
  ]
  const is = filter.value.status
  return [
    viewGroup(preferences.accountsView, (view) => (preferences.accountsView = view)),
    {
      key: 'status',
      label: t('accounts.status'),
      value: is === 'attention' ? '' : is,
      rest: '',
      set: (value) => (filter.value = { ...filter.value, status: value as AccountStatusFilter }),
      options: [
        { value: '', label: t('common.all') },
        ...states.filter(([value, count]) => count > 0 || is === value).map(([value, count]) => ({ value, label: t(`accounts.${value}`), count })),
      ],
    },
    {
      key: 'tag',
      label: t('accounts.tag'),
      value: filter.value.tag,
      rest: '',
      set: (value) => (filter.value = { ...filter.value, tag: value }),
      options: tagOptions.value,
    },
    {
      key: 'sort',
      label: t('accounts.sort.name'),
      value: preferences.accountsSort,
      rest: 'default',
      set: (value) => (preferences.accountsSort = value as AccountSort),
      options: SORTS.map((value) => ({ value, label: t(`accounts.sort.${value}`) })),
    },
  ]
})
</script>

<template>
  <FilterMenu :groups="groups" />
</template>
