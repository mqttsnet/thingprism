<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useDevices } from '../api'
import DeviceDrawer from '../components/DeviceDrawer.vue'
import DeviceTable from '../components/DeviceTable.vue'
import ServerList from '../components/ServerList.vue'
import { useConnectFlow } from '../connectFlow'

/** 电脑: where the tools run, the way to connect another one, and the servers this one works for. */
const { canEdit, allowed } = useWorkspace()
const devices = useDevices()
const connect = useConnectFlow()
const now = useNow()
const current = useQueryParam('id')
/** The system opened the app with a link (`thingprism://join?…`). */
const joinLink = useQueryParam('join')

/** This one first, then those that are on. */
const list = computed(() => [...(devices.data.value ?? [])].sort((a, b) => Number(b.is_this) - Number(a.is_this) || Number(b.online) - Number(a.online)))
</script>

<template>
  <PageHead :title="t('nav.devices')" :count="devices.data.value?.length" :description="t('devices.hint')">
    <UiButton v-if="allowed('instances.use')" kind="primary" icon="plus" @click="connect.start">{{ t('devices.connect.title') }}</UiButton>
  </PageHead>
  <AsyncState :query="devices" :what="t('nav.devices')">
    <div class="tp-scroll tp-table-box list">
      <EmptyState v-if="!list.length" icon="pc" :title="t('devices.emptyTitle')" :description="t('devices.emptyHint')" />
      <DeviceTable v-else :devices="list" :now="now" :current="current" :editable="canEdit" @open="(id) => (current = current === id ? null : id)" />
      <ServerList v-model:given="joinLink" />
    </div>
  </AsyncState>
  <DeviceDrawer v-model:id="current" />
</template>

<style scoped>
.list {
  margin-top: 8px;
}
</style>
