<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PageHead from '@/shared/ui/PageHead.vue'

import { useDevices } from '../api'
import DeviceDrawer from '../components/DeviceDrawer.vue'
import DeviceTable from '../components/DeviceTable.vue'

/** 电脑: where the tools run. The nearest way to each is found by itself. */
const { canEdit } = useWorkspace()
const devices = useDevices()
const now = useNow()
const current = useQueryParam('id')

/** This one first, then those that are on. */
const list = computed(() => [...(devices.data.value ?? [])].sort((a, b) => Number(b.is_this) - Number(a.is_this) || Number(b.online) - Number(a.online)))
</script>

<template>
  <PageHead :title="t('nav.devices')" :count="devices.data.value?.length" :description="t('devices.hint')" />
  <AsyncState :query="devices" :what="t('nav.devices')">
    <EmptyState v-if="!list.length" icon="pc" :title="t('devices.emptyTitle')" :description="t('devices.emptyHint')" />
    <div v-else class="tp-scroll tp-table-box list">
      <DeviceTable :devices="list" :now="now" :current="current" :editable="canEdit" @open="(id) => (current = current === id ? null : id)" />
    </div>
  </AsyncState>
  <DeviceDrawer v-model:id="current" />
</template>

<style scoped>
.list {
  margin-top: 8px;
}
</style>
