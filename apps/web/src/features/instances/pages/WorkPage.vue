<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import NeedsComputer from '@/features/devices/components/NeedsComputer.vue'
import { useConnectFlow } from '@/features/devices/connectFlow'
import { useComputers } from '@/features/devices/useComputers'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useInstances } from '../api'
import ConversationTable from '../components/ConversationTable.vue'
import WindowTable from '../components/WindowTable.vue'
import { isLive, isWorthShowing } from '../state'
import { useWindowActions } from '../useWindowActions'
import { useWindowForm } from '../windowForm'

/** 工作: the tools that work on somebody's computer, several at once, each with its own account. */
const { canEdit } = useWorkspace()
const windows = useInstances()
const now = useNow()
const form = useWindowForm()
const actions = useWindowActions()
const connect = useConnectFlow()
const { lacks } = useComputers('run')
/** Somebody who has not connected a computer yet: that comes before a window. */
const starts = computed(() => canEdit.value && lacks.value === 'computer')

const list = computed(() => (windows.data.value ?? []).filter(isWorthShowing))
const mine = computed(() => list.value.filter((w) => w.mine))
const query = useQueryParam<'history'>('tab')
const tab = computed({ get: () => query.value ?? 'windows', set: (value) => (query.value = value === 'history' ? value : null) })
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
    <template v-if="canEdit">
      <UiButton v-if="mine.some(isLive)" icon="stop" @click="actions.stopAll">{{ t('windows.stopAll') }}</UiButton>
      <UiButton v-if="!starts" kind="primary" icon="plus" @click="form.create()">{{ t('windows.create') }}</UiButton>
    </template>
  </PageHead>
  <ConversationTable v-if="tab === 'history'" :now="now" :editable="canEdit" />
  <AsyncState v-else :query="windows" :what="t('windows.window')">
    <NeedsComputer v-if="starts && list.length" class="needs" />
    <EmptyState v-if="list.length === 0 && starts" icon="pc" :title="t('devices.connect.title')" :description="t('devices.connect.hint')">
      <UiButton kind="primary" icon="plus" @click="connect.start">{{ t('devices.connect.title') }}</UiButton>
    </EmptyState>
    <EmptyState v-else-if="list.length === 0" icon="run" :title="t('windows.emptyTitle')" :description="t('windows.createHint')" />
    <div v-else class="tp-scroll tp-table-box">
      <WindowTable :windows="list" :now="now" :editable="canEdit" @edit="form.edit" />
    </div>
  </AsyncState>
</template>

<style scoped>
.needs {
  flex: none;
  margin-bottom: 10px;
}
</style>
