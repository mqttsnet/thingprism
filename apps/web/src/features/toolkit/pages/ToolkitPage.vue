<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import NeedsComputer from '@/features/devices/components/NeedsComputer.vue'
import { useComputers } from '@/features/devices/useComputers'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useToolkit, useToolkitSources, type Kind } from '../api'
import AddSheet from '../components/AddSheet.vue'
import SourcesSheet from '../components/SourcesSheet.vue'
import ToolkitDrawer from '../components/ToolkitDrawer.vue'
import ToolkitTable from '../components/ToolkitTable.vue'
import { costOf, KINDS, toolsFor } from '../kinds'
import { useToolkitActions } from '../useToolkitActions'

/** 技能·MCP: set up once, given to every tool. */
const workspace = useWorkspace()
const { own, lacks } = useComputers('view')
/** Skills and servers are programs that run on a computer, so only on one's own. */
const canEdit = computed(() => workspace.canEdit.value && own.value)
const toolkit = useToolkit()
const sources = useToolkitSources()
const accounts = useAccounts()
const { providers } = useVendors()
const actions = useToolkitActions()

const query = useQueryParam<Kind>('kind')
const kind = computed<Kind>({ get: () => query.value ?? 'skill', set: (value) => (query.value = value === 'skill' ? null : value) })
const current = useQueryParam('id')
const adding = ref(false)
const linking = ref(false)

const all = computed(() => toolkit.data.value ?? [])
const items = computed(() => all.value.filter((i) => i.kind === kind.value))
const used = computed(() => new Set((accounts.data.value ?? []).flatMap((a) => a.logins.map((l) => l.provider))))
const tools = computed(() => toolsFor(kind.value, providers.value, items.value, used.value))
const updatable = computed(() => items.value.filter((i) => i.update_to))
const linked = computed(() => (sources.data.value ?? []).filter((s) => s.enabled && s.present).length)

const testing = ref(false)
async function testAll() {
  testing.value = true
  await actions.testAll(items.value)
  testing.value = false
}
</script>

<template>
  <PageHead :title="t('toolkit.title')" :description="t('toolkit.about')">
    <Segmented
      v-model="kind"
      :label="t('toolkit.title')"
      :options="KINDS.map((value) => ({ value, label: `${t(`toolkit.kind.${value}`)} ${all.filter((i) => i.kind === value).length}` }))"
      @update:model-value="current = null"
    />
    <UiButton v-if="canEdit" kind="primary" icon="plus" @click="adding = true">{{ t('common.add') }}</UiButton>
  </PageHead>
  <NeedsComputer v-if="workspace.canEdit.value && lacks === 'computer'" class="needs" />
  <AsyncState v-if="!(toolkit.isError.value && lacks === 'computer')" :query="toolkit" :what="t('toolkit.title')">
    <div class="bar">
      <UiButton kind="link" icon="swap" :disabled="!canEdit" @click="linking = true">
        {{ linked ? t('toolkit.inStep', { count: linked }) : t('toolkit.notInStep') }}
      </UiButton>
      <span class="tp-spacer" />
      <template v-if="kind === 'mcp' && items.length">
        <span class="tp-sub" :title="t('toolkit.costHint')">{{ t('toolkit.costEach', { tokens: formatTokens(costOf(items)) }) }}</span>
        <UiButton v-if="canEdit" kind="link" :loading="testing" @click="testAll">{{ t('toolkit.testAll') }}</UiButton>
      </template>
      <UiButton v-else-if="canEdit && updatable.length" kind="link" @click="actions.upgrade(updatable)">{{ t('toolkit.updateAll', { count: updatable.length }) }}</UiButton>
    </div>
    <EmptyState v-if="!items.length" :icon="kind === 'mcp' ? 'mcp' : kind === 'skill' ? 'star' : 'file'" :title="t(`toolkit.empty.${kind}.title`)" :description="t(`toolkit.empty.${kind}.hint`)" />
    <div v-else class="tp-scroll tp-table-box list">
      <ToolkitTable :kind="kind" :items="items" :tools="tools" :current="current" :editable="canEdit" @open="(id) => (current = current === id ? null : id)" />
    </div>
  </AsyncState>
  <ToolkitDrawer v-model:id="current" :items="items" :tools="tools" />
  <AddSheet v-model:open="adding" :kind="kind" :tools="tools" />
  <SourcesSheet v-model:open="linking" />
</template>

<style scoped>
.needs {
  flex: none;
  margin: 8px 0;
}

.bar {
  display: flex;
  flex: none;
  align-items: center;
  gap: 16px;
  min-height: 38px;
}

.list {
  margin: 0 -10px;
}
</style>
