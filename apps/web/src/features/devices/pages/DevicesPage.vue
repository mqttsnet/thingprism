<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useInstances } from '@/features/instances/api'
import { isSyncLink } from '@/features/sync/entry'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import FilterMenu from '@/shared/ui/FilterMenu.vue'
import { FEW, viewGroup } from '@/shared/ui/listView'
import PageHead from '@/shared/ui/PageHead.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useDevices, type Device } from '../api'
import DeviceCards from '../components/DeviceCards.vue'
import DeviceDrawer from '../components/DeviceDrawer.vue'
import DeviceTable from '../components/DeviceTable.vue'
import ServerList from '../components/ServerList.vue'
import { useConnectFlow } from '../connectFlow'

/** 电脑: where the tools run, the way to connect another one, and the servers this one works for. */
const preferences = usePreferences()
const { canEdit, allowed } = useWorkspace()
const devices = useDevices()
const windows = useInstances()
const connect = useConnectFlow()
const now = useNow()
const current = useQueryParam('id')
/** The system opened the app with a link (`thingprism://join?…`). One for sync belongs to another page. */
const joinLink = useQueryParam('join')
const router = useRouter()
watch(joinLink, (link) => link && isSyncLink(link) && router.replace({ name: 'settings-sync', query: { link } }), { immediate: true })

const query = ref('')
const status = ref<'all' | 'online' | 'offline'>('all')

/** Where somebody is waited for first, then this one, then those that are on. */
const waiting = computed(() => {
  const count = new Map<string, number>()
  for (const w of windows.data.value ?? []) if (w.device_id && w.state === 'waiting') count.set(w.device_id, (count.get(w.device_id) ?? 0) + 1)
  return count
})
const waits = (d: Device) => Number(waiting.value.has(d.id))
const list = computed(() => [...(devices.data.value ?? [])].sort((a, b) => waits(b) - waits(a) || Number(b.is_this) - Number(a.is_this) || Number(b.online) - Number(a.online)))
const onlineCount = computed(() => list.value.filter((d) => d.online).length)
const offlineCount = computed(() => list.value.length - onlineCount.value)

const shown = computed(() => {
  const words = query.value.toLowerCase().split(/\s+/).filter(Boolean)
  return list.value.filter((d) => {
    if (status.value === 'online' && !d.online) return false
    if (status.value === 'offline' && d.online) return false
    if (!words.length) return true
    const text = [d.name, d.os, ...d.tools.map((tool) => tool.provider)].join(' ').toLowerCase()
    return words.every((w) => text.includes(w))
  })
})
const hasFilters = computed(() => !!query.value.trim() || status.value !== 'all')

function clearFilters() {
  query.value = ''
  status.value = 'all'
}
</script>

<template>
  <PageHead :title="t('nav.devices')" :count="devices.data.value?.length" :description="t('devices.hint')">
    <FilterMenu v-if="list.length" :groups="[viewGroup(preferences.devicesView, (view) => (preferences.devicesView = view))]" />
    <UiButton v-if="allowed('instances.use')" kind="primary" icon="plus" @click="connect.start">{{ t('devices.connect.title') }}</UiButton>
  </PageHead>
  <AsyncState :query="devices" :what="t('nav.devices')">
    <div v-if="list.length > FEW" class="bar">
      <SearchField v-model="query" :label="t('devices.search')" :placeholder="t('devices.searchHint')" />
      <PillFilter
        v-model="status"
        :label="t('devices.statusFilter')"
        :options="[
          { value: 'all', label: t('common.all'), count: list.length },
          { value: 'online', label: t('devices.online'), count: onlineCount },
          { value: 'offline', label: t('devices.offline'), count: offlineCount },
        ]"
      />
    </div>

    <div class="tp-scroll">
      <EmptyState v-if="!list.length" icon="pc" :title="t('devices.emptyTitle')" :description="t('devices.emptyHint')">
        <UiButton v-if="allowed('instances.use')" kind="primary" icon="plus" @click="connect.start">{{ t('devices.connect.title') }}</UiButton>
      </EmptyState>
      <EmptyState v-else-if="!shown.length && hasFilters" icon="search" :title="t('devices.noMatch')">
        <UiButton kind="link" @click="clearFilters">{{ t('devices.clearFilters') }}</UiButton>
      </EmptyState>
      <DeviceCards
        v-else-if="preferences.devicesView === 'cards'"
        :devices="shown"
        :waiting="waiting"
        :now="now"
        :current="current"
        :editable="canEdit"
        @open="(id) => (current = current === id ? null : id)"
      />
      <div v-else class="tp-table-box">
        <DeviceTable :devices="shown" :waiting="waiting" :now="now" :current="current" :editable="canEdit" @open="(id) => (current = current === id ? null : id)" />
      </div>
      <ServerList v-model:given="joinLink" />
    </div>
  </AsyncState>
  <DeviceDrawer v-model:id="current" />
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
</style>
