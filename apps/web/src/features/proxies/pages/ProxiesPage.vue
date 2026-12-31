<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { countryName } from '@/shared/icons/flags'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import FilterMenu, { type FilterGroup } from '@/shared/ui/FilterMenu.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { FEW, viewGroup } from '@/shared/ui/listView'
import PageHead from '@/shared/ui/PageHead.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useProxies, useProxySettings, type Proxy } from '../api'
import AddProxySheet from '../components/AddProxySheet.vue'
import AssignSheet from '../components/AssignSheet.vue'
import CheckSettings from '../components/CheckSettings.vue'
import PasteSheet from '../components/PasteSheet.vue'
import ProxyBatchBar from '../components/ProxyBatchBar.vue'
import ProxyCards from '../components/ProxyCards.vue'
import ProxyDrawer from '../components/ProxyDrawer.vue'
import ProxyTable from '../components/ProxyTable.vue'
import { countriesOf, crowded, filterAndSortProxies, isProblem, type ProxySort, type ProxyStatusFilter } from '../state'
import { useProxyActions } from '../useProxyActions'

/** 代理: the ways out, whether they work and how clean they are, and who uses which. */
const preferences = usePreferences()
const { allowed } = useWorkspace()
const canEdit = computed(() => allowed('proxies.manage'))
const proxies = useProxies()
const accounts = useAccounts()
const settings = useProxySettings()
const now = useNow()
const actions = useProxyActions()

const current = useQueryParam('id')
const adding = ref(false)
const pasting = ref(false)
const configuring = ref(false)
const assigning = ref<Proxy | null>(null)
const checking = ref(false)
const selected = ref<ReadonlySet<string>>(new Set())

const list = computed(() => proxies.data.value ?? [])
const countries = computed(() => countriesOf(list.value))
const chosen = ref('')
/** A country that is gone from the list no longer filters it. */
const country = computed({ get: () => (countries.value.some((c) => c.country === chosen.value) ? chosen.value : ''), set: (c) => (chosen.value = c) })
const status = ref<ProxyStatusFilter>('all')
const sort = ref<ProxySort>('default')
const words = ref('')
const problems = computed(() => list.value.filter(isProblem))
const shown = computed(() =>
  filterAndSortProxies(list.value, { country: country.value, status: status.value, q: words.value, sort: sort.value }),
)
const hasFilters = computed(() => !!country.value || status.value !== 'all' || !!words.value.trim())
const shared = computed(() => (country.value ? null : crowded(list.value, accounts.data.value ?? [])))
const selectedList = computed(() => list.value.filter((p) => selected.value.has(p.id)))

watch(list, (items) => {
  const valid = new Set(items.map((p) => p.id))
  if ([...selected.value].some((id) => !valid.has(id))) {
    selected.value = new Set([...selected.value].filter((id) => valid.has(id)))
  }
})

function clearFilters() {
  chosen.value = ''
  status.value = 'all'
  words.value = ''
}

/** Pressing it again takes the filter off. */
const problem = computed<string>({ get: () => status.value, set: () => (status.value = status.value === 'problem' ? 'all' : 'problem') })
const SORTS: readonly ProxySort[] = ['default', 'latency', 'quality', 'users']
/** What is not used every day. */
const filters = computed<FilterGroup[]>(() => [
  viewGroup(preferences.proxiesView, (view) => (preferences.proxiesView = view)),
  {
    key: 'status',
    label: t('proxies.status.name'),
    value: status.value === 'problem' ? 'all' : status.value,
    rest: 'all',
    set: (value) => (status.value = value as ProxyStatusFilter),
    options: [
      { value: 'all', label: t('common.all') },
      { value: 'ok', label: t('proxies.status.ok') },
      { value: 'idle', label: t('proxies.status.idle') },
    ],
  },
  {
    key: 'country',
    label: t('proxies.country'),
    value: country.value,
    rest: '',
    set: (value) => (country.value = value),
    options: countries.value.length > 1 ? [{ value: '', label: t('common.all') }, ...countries.value.map((c) => ({ value: c.country, label: countryName(c.country), country: c.country, count: c.count }))] : [],
  },
  {
    key: 'sort',
    label: t('proxies.sort.name'),
    value: sort.value,
    rest: 'default',
    set: (value) => (sort.value = value as ProxySort),
    options: SORTS.map((value) => ({ value, label: t(`proxies.sort.${value}`) })),
  },
])
const more = computed<MenuAction[]>(() => [
  ...(actions.direct.value ? [{ key: 'distribute', icon: 'users', label: t('proxies.distribute'), run: () => void actions.distribute() }] : []),
  ...(problems.value.length ? [{ key: 'problems', icon: 'radar', label: t('proxies.checkProblems'), run: () => void checkProblems() }] : []),
])

async function checkProblems() {
  checking.value = true
  await actions.checkMany(problems.value.map((p) => p.id))
  checking.value = false
}

const checkedText = computed(() => {
  const minutes = settings.data.value?.interval_minutes
  const last = list.value.flatMap((p) => p.checked_at ?? []).sort().at(-1)
  return [
    minutes === undefined ? '' : minutes ? t('proxies.every', { count: minutes }) : t('proxies.notAutomatic'),
    last ? sinceText(last, now.value) : '',
  ]
    .filter(Boolean)
    .join(' · ')
})
const defaultName = computed(() => {
  const id = settings.data.value?.default_proxy_id
  return (id && proxies.byId.value.get(id)?.name) || t('accounts.direct')
})

async function checkAll() {
  checking.value = true
  await actions.check()
  checking.value = false
}
</script>

<template>
  <PageHead :title="t('nav.proxies')" :count="proxies.data.value?.length">
    <UiButton v-if="canEdit && checkedText" kind="link" class="checked" @click="configuring = true">{{ checkedText }}</UiButton>
    <IconButton v-if="canEdit && list.length" icon="refresh" :label="t('proxies.checkAll')" :loading="checking" @click="checkAll" />
    <FilterMenu v-if="list.length" :groups="filters" />
    <template v-if="canEdit">
      <ActionMenu v-if="more.length" :actions="more" />
      <UiButton icon="copy" @click="pasting = true">{{ t('proxies.paste') }}</UiButton>
      <UiButton kind="primary" icon="plus" @click="adding = true">{{ t('proxies.add') }}</UiButton>
    </template>
  </PageHead>
  <AsyncState :query="proxies" :what="t('nav.proxies')">
    <EmptyState v-if="!list.length" icon="globe" :title="t('proxies.emptyTitle')" :description="t('proxies.emptyHint')">
      <div v-if="canEdit" class="empty-actions">
        <UiButton kind="primary" icon="plus" @click="adding = true">{{ t('proxies.add') }}</UiButton>
        <UiButton icon="copy" @click="pasting = true">{{ t('proxies.paste') }}</UiButton>
      </div>
    </EmptyState>
    <template v-else>
      <div v-if="list.length > FEW" class="bar">
        <SearchField v-model="words" :label="t('proxies.search')" :placeholder="t('proxies.search')" />
        <span class="tp-spacer" />
        <PillFilter
          v-if="problems.length || problem === 'problem'"
          v-model="problem"
          :label="t('proxies.status.name')"
          :options="[{ value: 'problem', label: t('proxies.status.problem'), count: problems.length }]"
        />
      </div>
      <Banner v-if="shared" icon="users" class="shared">
        <b>{{ t('proxies.sharedBy', { count: shared.count, name: shared.proxy.name }) }}</b>
        <span class="tp-sub"> {{ t('proxies.sharedHint') }}</span>
        <template v-if="canEdit" #action><UiButton size="s" @click="assigning = shared.proxy">{{ t('common.change') }}</UiButton></template>
      </Banner>
      <EmptyState v-if="!shown.length && hasFilters" icon="globe" :title="t('proxies.noMatch')">
        <UiButton kind="link" @click="clearFilters">{{ t('proxies.clearFilters') }}</UiButton>
      </EmptyState>
      <div v-else-if="preferences.proxiesView === 'cards'" class="tp-scroll">
        <ProxyCards
          v-model:selected="selected"
          :proxies="shown"
          :now="now"
          :current="current"
          :default-proxy-id="settings.data.value?.default_proxy_id"
          :checking="checking"
          :editable="canEdit"
          @open="(id) => (current = current === id ? null : id)"
          @assign="(proxy) => (assigning = proxy)"
        />
      </div>
      <div v-else class="tp-scroll tp-table-box list">
        <ProxyTable
          v-model:selected="selected"
          :proxies="shown"
          :now="now"
          :current="current"
          :default-proxy-id="settings.data.value?.default_proxy_id"
          :checking="checking"
          :editable="canEdit"
          @open="(id) => (current = current === id ? null : id)"
          @assign="(proxy) => (assigning = proxy)"
        />
      </div>
      <ProxyBatchBar v-if="canEdit && selectedList.length" :proxies="selectedList" @clear="selected = new Set()" />
      <SettingRow v-if="settings.data.value" icon="globe" :title="t('proxies.defaultTitle')" :description="t('proxies.defaultHint')">
        <UiButton v-if="canEdit" @click="actions.setDefault">{{ defaultName }}</UiButton>
        <span v-else class="tp-sub">{{ defaultName }}</span>
      </SettingRow>
    </template>
  </AsyncState>

  <ProxyDrawer v-model:id="current" :now="now" @settings="configuring = true" @assign="(proxy) => (assigning = proxy)" />
  <AddProxySheet v-model:open="adding" @added="(proxy) => (current = proxy.id)" />
  <PasteSheet v-model:open="pasting" />
  <CheckSettings v-model:open="configuring" />
  <AssignSheet v-model:proxy="assigning" />
</template>

<style scoped>
.bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0 8px;
}

@media (max-width: 760px) {
  .checked {
    display: none;
  }
}

.shared {
  flex: none;
  margin-bottom: 6px;
}

.list {
  margin: 0 -10px;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}
</style>
