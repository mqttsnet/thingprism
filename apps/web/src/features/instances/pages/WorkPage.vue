<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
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
      <UiButton kind="primary" icon="plus" @click="form.create()">{{ t('windows.create') }}</UiButton>
    </template>
  </PageHead>
  <ConversationTable v-if="tab === 'history'" :now="now" :editable="canEdit" />
  <AsyncState v-else :query="windows" :what="t('windows.window')">
    <EmptyState v-if="list.length === 0" icon="run" :title="t('windows.emptyTitle')" :description="t('windows.createHint')" />
    <div v-else class="tp-scroll tp-table-box list">
      <WindowTable :windows="list" :now="now" :editable="canEdit" @edit="form.edit" />
    </div>
  </AsyncState>
</template>

<style scoped>
.list {
  margin-top: 10px;
}
</style>
