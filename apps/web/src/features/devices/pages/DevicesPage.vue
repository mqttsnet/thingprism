<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useInstances } from '@/features/instances/api'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useDevices, type Device } from '../api'
import DeviceDrawer from '../components/DeviceDrawer.vue'
import DeviceTable from '../components/DeviceTable.vue'
import ServerList from '../components/ServerList.vue'
import { useConnectFlow } from '../connectFlow'

/** 电脑: where the tools run, the way to connect another one, and the servers this one works for. */
const { canEdit, allowed } = useWorkspace()
const devices = useDevices()
const windows = useInstances()
const connect = useConnectFlow()
const now = useNow()
const current = useQueryParam('id')
/** The system opened the app with a link (`thingprism://join?…`). */
const joinLink = useQueryParam('join')

/** Where somebody is waited for first, then this one, then those that are on. */
const waiting = computed(() => {
  const count = new Map<string, number>()
  for (const w of windows.data.value ?? []) if (w.device_id && w.state === 'waiting') count.set(w.device_id, (count.get(w.device_id) ?? 0) + 1)
  return count
})
const waits = (d: Device) => Number(waiting.value.has(d.id))
const list = computed(() => [...(devices.data.value ?? [])].sort((a, b) => waits(b) - waits(a) || Number(b.is_this) - Number(a.is_this) || Number(b.online) - Number(a.online)))
</script>

<template>
  <PageHead :title="t('nav.devices')" :count="devices.data.value?.length" :description="t('devices.hint')">
    <UiButton v-if="allowed('instances.use')" kind="primary" icon="plus" @click="connect.start">{{ t('devices.connect.title') }}</UiButton>
  </PageHead>
  <AsyncState :query="devices" :what="t('nav.devices')">
    <div class="tp-scroll tp-table-box">
      <EmptyState v-if="!list.length" icon="pc" :title="t('devices.emptyTitle')" :description="t('devices.emptyHint')" />
      <DeviceTable v-else :devices="list" :waiting="waiting" :now="now" :current="current" :editable="canEdit" @open="(id) => (current = current === id ? null : id)" />
      <ServerList v-model:given="joinLink" />
    </div>
  </AsyncState>
  <DeviceDrawer v-model:id="current" />
</template>
