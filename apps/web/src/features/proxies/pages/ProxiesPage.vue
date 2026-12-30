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
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import ViewToggle from '@/shared/ui/ViewToggle.vue'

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
    <template v-if="canEdit">
      <UiButton v-if="list.length" icon="users" @click="actions.distribute">{{ t('proxies.distribute') }}</UiButton>
      <UiButton v-if="list.length" icon="radar" :loading="checking" @click="checkAll">{{ t('proxies.checkAll') }}</UiButton>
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
      <div class="bar">
        <SearchField v-model="words" :label="t('proxies.search')" :placeholder="t('proxies.search')" />
        <PillFilter
          v-model="status"
          :label="t('proxies.status.name')"
          :options="[
            { value: 'all', label: t('common.all') },
            { value: 'ok', label: t('proxies.status.ok') },
            { value: 'problem', label: t('proxies.status.problem'), count: problems.length || undefined },
            { value: 'idle', label: t('proxies.status.idle') },
          ]"
        />
        <PillFilter
          v-if="countries.length > 1"
          v-model="country"
          :label="t('proxies.country')"
          :options="[
            { value: '', label: t('common.all') },
            ...countries.map((c) => ({ value: c.country, label: countryName(c.country), country: c.country, count: c.count })),
          ]"
          compact
        />
        <PillFilter
          v-model="sort"
          :label="t('proxies.sort.name')"
          :options="[
            { value: 'default', label: t('proxies.sort.default') },
            { value: 'latency', label: t('proxies.sort.latency') },
            { value: 'quality', label: t('proxies.sort.quality') },
            { value: 'users', label: t('proxies.sort.users') },
          ]"
          compact
        />
        <span class="tp-spacer" />
        <UiButton v-if="canEdit && problems.length" kind="link" icon="radar" :loading="checking" @click="checkProblems">
          {{ t('proxies.checkProblems') }} ({{ problems.length }})
        </UiButton>
        <UiButton v-if="checkedText" kind="link" icon="clock" @click="configuring = true">{{ checkedText }}</UiButton>
        <ViewToggle v-model="preferences.proxiesView" />
      </div>
      <Banner v-if="shared" icon="users" class="shared">
        <b>{{ t('proxies.sharedBy', { count: shared.count, name: shared.proxy.name }) }}</b>
        <span class="tp-sub"> {{ t('proxies.sharedHint') }}</span>
        <template v-if="canEdit" #action><UiButton size="s" @click="actions.distribute">{{ t('proxies.distribute') }}</UiButton></template>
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
  margin: 14px 0 8px;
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
