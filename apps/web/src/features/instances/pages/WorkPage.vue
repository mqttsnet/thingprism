<script setup lang="ts">
import { computed, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { leadWindow, windowValue } from '@/features/accounts/quota'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import NeedsComputer from '@/features/devices/components/NeedsComputer.vue'
import { useConnectFlow } from '@/features/devices/connectFlow'
import { useComputers } from '@/features/devices/useComputers'
import { usePools } from '@/features/pools/api'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import FilterMenu from '@/shared/ui/FilterMenu.vue'
import Icon from '@/shared/ui/Icon.vue'
import { FEW, viewGroup } from '@/shared/ui/listView'
import PageHead from '@/shared/ui/PageHead.vue'
import PillFilter, { type PillOption } from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useInstances } from '../api'
import ConversationTable from '../components/ConversationTable.vue'
import WindowCards from '../components/WindowCards.vue'
import WindowTable from '../components/WindowTable.vue'
import { useHistoryFilter } from '../history'
import { isLive, isWorthShowing } from '../state'
import { useLaunch } from '../useLaunch'
import { usePointedOut } from '../usePointedOut'
import { useWindowActions } from '../useWindowActions'
import { useWindowForm } from '../windowForm'

/** 工作: the tools that work on somebody's computer, several at once, each with its own account. */
const preferences = usePreferences()
const { canEdit } = useWorkspace()
const windows = useInstances()
const accounts = useAccounts()
const pools = usePools()
const devices = useDevices()
const { vendorIcon, providerIcon, providerName, vendorById } = useVendors()
const signIn = useSignInFlow()
const { launchAccount, launchPool } = useLaunch()
const now = useNow()
const form = useWindowForm()
const actions = useWindowActions()
const connect = useConnectFlow()
const { lacks } = useComputers('run')
/** Somebody who has not connected a computer yet: that comes before a window. */
const starts = computed(() => canEdit.value && lacks.value === 'computer')

const list = computed(() => (windows.data.value ?? []).filter(isWorthShowing))
const mine = computed(() => list.value.filter((w) => w.mine))

type WindowStatusFilter = 'all' | 'live' | 'attention' | 'stopped'
const search = ref('')
const statusFilter = ref<WindowStatusFilter>('all')

const liveCount = computed(() => list.value.filter(isLive).length)
const attentionCount = computed(() => list.value.filter((w) => w.state === 'failed' || w.state === 'waiting').length)
const stoppedCount = computed(() => list.value.filter((w) => !isLive(w) && w.state !== 'failed').length)

const statusOptions = computed<PillOption<WindowStatusFilter>[]>(() => {
  const opts: PillOption<WindowStatusFilter>[] = [
    { value: 'all', label: t('common.all'), count: list.value.length },
    { value: 'live', label: t('windows.filter.live'), count: liveCount.value },
  ]
  if (attentionCount.value > 0) opts.push({ value: 'attention', label: t('windows.filter.attention'), count: attentionCount.value })
  opts.push({ value: 'stopped', label: t('windows.filter.stopped'), count: stoppedCount.value })
  return opts
})

const shown = computed(() => {
  const words = search.value.toLowerCase().split(/\s+/).filter(Boolean)
  return list.value.filter((w) => {
    if (statusFilter.value === 'live' && !isLive(w)) return false
    if (statusFilter.value === 'attention' && w.state !== 'failed' && w.state !== 'waiting') return false
    if (statusFilter.value === 'stopped' && (isLive(w) || w.state === 'failed')) return false
    if (!words.length) return true
    const device = w.device_id ? devices.byId.value.get(w.device_id)?.name ?? '' : ''
    const text = [w.name, providerName(w.provider), w.working_dir, device].join(' ').toLowerCase()
    return words.every((word) => text.includes(word))
  })
})
const hasFilters = computed(() => !!search.value.trim() || statusFilter.value !== 'all')
function clearFilters() {
  search.value = ''
  statusFilter.value = 'all'
}

const launchPools = computed(() => (pools.data.value ?? []).filter((p) => p.use === 'launch' && p.members.length > 0))
const workAccounts = computed(() =>
  (accounts.data.value ?? [])
    .filter((a) => a.status !== 'paused' && (vendorById.value.get(a.vendor_id)?.work || a.logins.some((l) => l.use === 'work')))
    .slice(0, 8),
)
const history = useHistoryFilter()
const query = useQueryParam<'history'>('tab')
const tab = computed({ get: () => query.value ?? 'windows', set: (value) => (query.value = value === 'history' ? value : null) })

/** A notification leads to its window: it has to be in the list, whatever was filtered. */
const { pointed, letGo } = usePointedOut(windows, list, () => {
  clearFilters()
  tab.value = 'windows'
})
</script>

<template>
  <PageHead :title="t('windows.title')" :description="t('windows.description')">
    <Segmented
      v-model="tab"
      :label="t('windows.title')"
      :options="[
        { value: 'windows', label: t('windows.count', { count: list.length }) },
        { value: 'history', label: t('windows.history') },
      ]"
    />
    <FilterMenu v-if="tab === 'history'" :groups="history.groups.value" />
    <FilterMenu v-else-if="list.length" :groups="[viewGroup(preferences.windowsView, (view) => (preferences.windowsView = view))]" />
    <template v-if="canEdit">
      <UiButton v-if="mine.some(isLive)" icon="stop" @click="actions.stopAll">{{ t('windows.stopAll') }}</UiButton>
      <UiButton v-if="!starts" kind="primary" icon="plus" @click="form.create()">{{ t('windows.create') }}</UiButton>
    </template>
  </PageHead>
  <ConversationTable v-if="tab === 'history'" :now="now" :editable="canEdit" :looking="history" />
  <AsyncState v-else :query="windows" :what="t('windows.window')">
    <NeedsComputer v-if="starts && list.length" class="needs" />
    <EmptyState v-if="list.length === 0 && starts" icon="pc" :title="t('devices.connect.title')" :description="t('devices.connect.hint')">
      <UiButton kind="primary" icon="plus" @click="connect.start">{{ t('devices.connect.title') }}</UiButton>
    </EmptyState>
    <div v-else-if="list.length === 0" class="tp-scroll work-empty">
      <section class="empty-hero">
        <Tile icon="run" size="l" />
        <div class="empty-copy">
          <b>{{ t('windows.emptyTitle') }}</b>
          <p class="tp-sub">{{ t('windows.createHint') }}</p>
        </div>
        <div v-if="canEdit" class="empty-actions">
          <UiButton v-if="workAccounts.length || launchPools.length" kind="primary" icon="plus" @click="form.create()">
            {{ t('windows.create') }}
          </UiButton>
          <UiButton v-else kind="primary" icon="plus" @click="signIn.open({ kind: 'add', use: 'work' })">
            {{ t('windows.addWorkAccount') }}
          </UiButton>
        </div>
      </section>

      <section v-if="canEdit && (launchPools.length || workAccounts.length)" class="quick-launch">
        <h2>{{ t('windows.quickLaunch') }}</h2>
        <div class="launch-grid">
          <button v-for="pool in launchPools" :key="pool.id" type="button" class="launch-card" @click="launchPool(pool)">
            <Tile :icon="providerIcon(pool.provider) ?? 'pool'" />
            <span class="launch-text">
              <b class="tp-strong tp-ellipsis">{{ pool.name }}</b>
              <span class="tp-sub">
                {{ pool.remaining !== null ? `${pool.remaining}%` : t('pools.poolSizeShort', { count: pool.members.length }) }}
              </span>
            </span>
            <Icon name="play" :size="15" class="launch-play" />
          </button>
          <button v-for="acc in workAccounts" :key="acc.id" type="button" class="launch-card" @click="launchAccount(acc)">
            <Tile :icon="vendorIcon(acc.vendor_id)" />
            <span class="launch-text">
              <b class="tp-strong tp-ellipsis">{{ acc.name }}</b>
              <span class="tp-sub">{{ windowValue(leadWindow(acc)) }}</span>
            </span>
            <Icon name="play" :size="15" class="launch-play" />
          </button>
        </div>
      </section>
    </div>
    <template v-else>
      <div v-if="list.length > FEW" class="bar">
        <SearchField v-model="search" :label="t('windows.search')" :placeholder="t('windows.searchHint')" />
        <PillFilter v-model="statusFilter" :label="t('windows.statusFilter')" :options="statusOptions" />
      </div>
      <EmptyState v-if="!shown.length && hasFilters" icon="search" :title="t('windows.noMatch')">
        <UiButton kind="link" @click="clearFilters">{{ t('windows.clearFilters') }}</UiButton>
      </EmptyState>
      <div v-else-if="preferences.windowsView === 'cards'" class="tp-scroll" @pointerdown="letGo">
        <WindowCards :windows="shown" :now="now" :editable="canEdit" :pointed="pointed" @edit="form.edit" />
      </div>
      <div v-else class="tp-scroll tp-table-box" @pointerdown="letGo">
        <WindowTable :windows="shown" :now="now" :editable="canEdit" :pointed="pointed" @edit="form.edit" />
      </div>
    </template>
  </AsyncState>
</template>

<style scoped>
.needs {
  flex: none;
  margin-bottom: 10px;
}

.bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 10px 0 8px;
}

.work-empty {
  display: grid;
  align-content: start;
  gap: 20px;
  max-width: 860px;
  padding-top: 8px;
}

.empty-hero {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  padding: 20px 22px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
}

.empty-copy {
  display: grid;
  flex: 1;
  min-width: 220px;
  gap: 4px;
}

.empty-copy b {
  font-size: 17px;
  font-weight: 640;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.quick-launch {
  display: grid;
  gap: 10px;
}

.quick-launch h2 {
  margin: 0;
  color: var(--tp-text-muted);
  font-size: 13px;
  font-weight: 600;
}

.launch-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 10px;
}

.launch-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-m);
  background: var(--tp-surface);
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s,
    background-color 0.16s;
}

.launch-card:hover {
  border-color: var(--tp-secondary);
  background: var(--tp-soft);
}

.launch-text {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.launch-play {
  flex: none;
  color: var(--tp-text-faint);
}
</style>
