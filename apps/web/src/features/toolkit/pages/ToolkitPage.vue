<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { usePreferences } from '@/app/preferences'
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
import FilterMenu, { type FilterGroup } from '@/shared/ui/FilterMenu.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { FEW, viewGroup } from '@/shared/ui/listView'
import PageHead from '@/shared/ui/PageHead.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useToolkit, useToolkitSources, type Kind } from '../api'
import AddSheet from '../components/AddSheet.vue'
import SourcesSheet from '../components/SourcesSheet.vue'
import ToolkitCards from '../components/ToolkitCards.vue'
import ToolkitDrawer from '../components/ToolkitDrawer.vue'
import ToolkitTable from '../components/ToolkitTable.vue'
import { matchesToolkitFilter, NO_TOOLKIT_FILTER, toolkitSummary, type ToolkitFilter, type ToolkitStatusFilter } from '../filters'
import { costOf, KINDS, toolsFor } from '../kinds'
import { useToolkitActions } from '../useToolkitActions'

/** 技能·MCP: set up once, given to every tool. */
const preferences = usePreferences()
const workspace = useWorkspace()
const { own, lacks } = useComputers('view')
/** Skills and servers are programs that run on a computer, so only on one's own. */
const canEdit = computed(() => workspace.canEdit.value && own.value)
const toolkit = useToolkit()
const sources = useToolkitSources()
const accounts = useAccounts()
const { providers, providerIcon } = useVendors()
const actions = useToolkitActions()

const query = useQueryParam<Kind>('kind')
const current = useQueryParam('id')
const kind = computed<Kind>(() => (query.value && KINDS.includes(query.value) ? query.value : 'skill'))

function chooseKind(next: Kind | null) {
  if (!next || next === kind.value) return
  query.value = next === 'skill' ? null : next
  current.value = null
}

const filter = ref<ToolkitFilter>({ ...NO_TOOLKIT_FILTER })
watch(kind, () => {
  filter.value = { ...NO_TOOLKIT_FILTER }
})

const adding = ref(false)
const linking = ref(false)

const all = computed(() => toolkit.data.value ?? [])
const countsByKind = computed<Record<Kind, number>>(() => {
  const counts: Record<Kind, number> = { skill: 0, mcp: 0, rule: 0 }
  for (const item of all.value) counts[item.kind] += 1
  return counts
})
const kindOptions = computed(() => KINDS.map((value) => ({ value, label: `${t(`toolkit.kind.${value}`)} ${countsByKind.value[value]}` })))

const items = computed(() => all.value.filter((i) => i.kind === kind.value))
const summary = computed(() => toolkitSummary(items.value))
const used = computed(() => new Set((accounts.data.value ?? []).flatMap((a) => a.logins.map((l) => l.provider))))
const tools = computed(() => toolsFor(kind.value, providers.value, items.value, used.value))
const shown = computed(() => items.value.filter((i) => matchesToolkitFilter(i, filter.value)))
const hasFilters = computed(() => !!filter.value.query.trim() || filter.value.status !== 'all' || !!filter.value.tool)

const updatable = computed(() => items.value.filter((i) => i.update_to))
const linked = computed(() => (sources.data.value ?? []).filter((s) => s.enabled && s.present).length)
const mcpCost = computed(() => (kind.value === 'mcp' ? costOf(items.value) : 0))

/** Pressing it again takes the filter off. */
const attention = computed<string>({
  get: () => filter.value.status,
  set: () => (filter.value = { ...filter.value, status: filter.value.status === 'attention' ? 'all' : 'attention' }),
})
/** What is not used every day. */
const filters = computed<FilterGroup[]>(() => [
  viewGroup(preferences.toolkitView, (view) => (preferences.toolkitView = view)),
  {
    key: 'status',
    label: t('toolkit.filterStatus'),
    value: filter.value.status === 'attention' ? 'all' : filter.value.status,
    rest: 'all',
    set: (value) => (filter.value = { ...filter.value, status: value as ToolkitStatusFilter }),
    options: [
      { value: 'all', label: t('common.all') },
      { value: 'enabled', label: t('toolkit.filter.enabled'), count: summary.value.enabled },
      { value: 'disabled', label: t('toolkit.filter.disabled'), count: summary.value.disabled },
    ],
  },
  {
    key: 'tool',
    label: t('toolkit.filterTool'),
    value: filter.value.tool,
    rest: '',
    set: (value) => (filter.value = { ...filter.value, tool: value }),
    options: [
      { value: '', label: t('common.all') },
      ...tools.value.map((tool) => ({
        value: tool.id,
        label: tool.name,
        icon: providerIcon(tool.id),
        count: items.value.filter((item) => item.enabled_for.includes(tool.id)).length,
      })),
    ],
  },
])

function clearFilters() {
  filter.value = { ...NO_TOOLKIT_FILTER }
}

const testing = ref(false)
async function testAll() {
  testing.value = true
  await actions.testAll(items.value)
  testing.value = false
}
</script>

<template>
  <PageHead :title="t('toolkit.title')" :count="all.length" :description="t('toolkit.about')">
    <UiButton kind="link" icon="swap" :disabled="!canEdit" @click="linking = true">
      {{ linked ? t('toolkit.inStep', { count: linked }) : t('toolkit.notInStep') }}
    </UiButton>
    <UiButton v-if="canEdit" kind="primary" icon="plus" @click="adding = true">{{ t(`toolkit.add.${kind}.title`) }}</UiButton>
  </PageHead>

  <NeedsComputer v-if="workspace.canEdit.value && lacks === 'computer'" class="needs" />

  <AsyncState v-if="!(toolkit.isError.value && lacks === 'computer')" :query="toolkit" :what="t('toolkit.title')">
    <div class="nav-bar">
      <Segmented :model-value="kind" :label="t('toolkit.title')" :options="kindOptions" @update:model-value="chooseKind" />
      <span v-if="mcpCost > 0" class="tp-sub tp-number" :title="t('toolkit.costHint')">{{ t('toolkit.costEach', { tokens: formatTokens(mcpCost) }) }}</span>
      <span class="tp-spacer" />
      <PillFilter
        v-if="summary.attention || filter.status === 'attention'"
        v-model="attention"
        :label="t('toolkit.filterStatus')"
        :options="[{ value: 'attention', label: t('toolkit.filter.attention'), count: summary.attention }]"
      />
      <UiButton v-if="canEdit && updatable.length" @click="actions.upgrade(updatable)">{{ t('toolkit.updateAll', { count: updatable.length }) }}</UiButton>
      <IconButton v-if="kind === 'mcp' && items.length && canEdit" icon="refresh" :label="t('toolkit.testAll')" :loading="testing" @click="testAll" />
      <FilterMenu v-if="items.length" :groups="filters" />
    </div>

    <div v-if="items.length > FEW" class="filters">
      <SearchField v-model="filter.query" :label="t('toolkit.search')" :placeholder="t('toolkit.searchHint')" />
    </div>

    <EmptyState
      v-if="!items.length"
      :icon="kind === 'mcp' ? 'mcp' : kind === 'skill' ? 'star' : 'file'"
      :title="t(`toolkit.empty.${kind}.title`)"
      :description="t(`toolkit.empty.${kind}.hint`)"
    >
      <div v-if="canEdit" class="empty-actions">
        <UiButton kind="primary" icon="plus" @click="adding = true">{{ t(`toolkit.add.${kind}.title`) }}</UiButton>
        <UiButton v-if="kind !== 'rule'" icon="swap" @click="linking = true">{{ t('toolkit.syncSources') }}</UiButton>
      </div>
    </EmptyState>
    <EmptyState v-else-if="!shown.length && hasFilters" icon="search" :title="t('toolkit.noMatch')">
      <UiButton kind="link" @click="clearFilters">{{ t('toolkit.clearFilters') }}</UiButton>
    </EmptyState>
    <div v-else-if="preferences.toolkitView === 'cards'" class="tp-scroll">
      <ToolkitCards :items="shown" :tools="tools" :current="current" :editable="canEdit" @open="(id) => (current = current === id ? null : id)" />
    </div>
    <div v-else class="tp-scroll tp-table-box list">
      <ToolkitTable :kind="kind" :items="shown" :tools="tools" :current="current" :editable="canEdit" @open="(id) => (current = current === id ? null : id)" />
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

.nav-bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  margin: 10px 0 8px;
}

.filters {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.list {
  margin: 0 -10px;
}
</style>
