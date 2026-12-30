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
import PageHead from '@/shared/ui/PageHead.vue'
import PillFilter, { type PillOption } from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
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

const statusOptions = computed<PillOption<ToolkitStatusFilter>[]>(() => {
  const list: PillOption<ToolkitStatusFilter>[] = [
    { value: 'all', label: t('common.all'), count: summary.value.total },
    { value: 'enabled', label: t('toolkit.filter.enabled'), count: summary.value.enabled },
    { value: 'disabled', label: t('toolkit.filter.disabled'), count: summary.value.disabled },
  ]
  if (summary.value.attention > 0) {
    list.push({ value: 'attention', label: t('toolkit.filter.attention'), count: summary.value.attention })
  }
  return list
})

const toolOptions = computed<PillOption<string>[]>(() => [
  { value: '', label: t('common.all') },
  ...tools.value.map((tool) => ({
    value: tool.id,
    label: tool.name,
    icon: providerIcon(tool.id),
    count: items.value.filter((item) => item.enabled_for.includes(tool.id)).length,
  })),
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

      <div v-if="items.length" class="summary">
        <span class="stat-pill tp-sub tp-number">
          <StatusDot :tone="summary.enabled > 0 ? 'ok' : 'off'" />
          {{ t('toolkit.summaryEnabled', { enabled: summary.enabled, total: summary.total }) }}
        </span>
        <span v-if="kind === 'mcp' && mcpCost > 0" class="stat-pill tp-sub tp-number" :title="t('toolkit.costHint')">
          {{ t('toolkit.costEach', { tokens: formatTokens(mcpCost) }) }}
        </span>
        <button
          v-if="summary.attention > 0"
          type="button"
          class="stat-pill stat-warn"
          :aria-pressed="filter.status === 'attention'"
          @click="filter.status = filter.status === 'attention' ? 'all' : 'attention'"
        >
          <StatusDot tone="warn" />
          {{ t('toolkit.filter.attention') }} {{ summary.attention }}
        </button>
      </div>

      <span class="tp-spacer" />

      <div class="nav-actions">
        <UiButton v-if="kind === 'mcp' && items.length && canEdit" kind="link" icon="radar" :loading="testing" @click="testAll">
          {{ t('toolkit.testAll') }}
        </UiButton>
        <UiButton v-else-if="canEdit && updatable.length" kind="link" @click="actions.upgrade(updatable)">
          {{ t('toolkit.updateAll', { count: updatable.length }) }}
        </UiButton>
        <Segmented
          v-if="items.length"
          v-model="preferences.toolkitView"
          :label="t('toolkit.viewMode')"
          :options="[
            { value: 'cards', label: t('accounts.cards'), icon: 'cards' },
            { value: 'rows', label: t('accounts.rows'), icon: 'rows' },
          ]"
        />
      </div>
    </div>

    <div v-if="items.length" class="filters">
      <SearchField v-model="filter.query" :label="t('toolkit.search')" :placeholder="t('toolkit.searchHint')" />
      <PillFilter v-model="filter.status" :label="t('toolkit.filterStatus')" :options="statusOptions" />
      <PillFilter v-if="tools.length > 1" v-model="filter.tool" :label="t('toolkit.filterTool')" :options="toolOptions" compact />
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

.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.stat-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 10px;
  border-radius: var(--tp-radius-m);
  background: var(--tp-soft);
  font-size: 12.5px;
  white-space: nowrap;
}

.stat-warn {
  border: 1px solid color-mix(in srgb, var(--tp-warning) 35%, transparent);
  background: color-mix(in srgb, var(--tp-warning) 12%, transparent);
  color: var(--tp-warning);
  font-weight: 550;
  cursor: pointer;
}

.stat-warn[aria-pressed='true'] {
  border-color: var(--tp-warning);
}

.nav-actions {
  display: flex;
  align-items: center;
  gap: 10px;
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
