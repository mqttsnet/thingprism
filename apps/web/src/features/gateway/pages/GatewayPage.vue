<script setup lang="ts">
import { computed, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { usePools } from '@/features/pools/api'
import { attempt } from '@/shared/api/attempt'
import { labelText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import FilterMenu from '@/shared/ui/FilterMenu.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { FEW, viewGroup } from '@/shared/ui/listView'
import PageHead from '@/shared/ui/PageHead.vue'
import PillFilter from '@/shared/ui/PillFilter.vue'
import SearchField from '@/shared/ui/SearchField.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useGateway, useGatewayApi, useGatewayApps, useGatewayModels, type GatewayApp, type GatewayModel } from '../api'
import { mcpAddress, modelAddress } from '../clients'
import AddressCard from '../components/AddressCard.vue'
import AliasSheet from '../components/AliasSheet.vue'
import AppCards from '../components/AppCards.vue'
import AppSheet from '../components/AppSheet.vue'
import AppTable from '../components/AppTable.vue'
import ConnectSheet from '../components/ConnectSheet.vue'
import ModelCards from '../components/ModelCards.vue'
import ModelTable from '../components/ModelTable.vue'
import OtherModels from '../components/OtherModels.vue'
import RequestTable from '../components/RequestTable.vue'
import ScopePicker from '../components/ScopePicker.vue'
import { useMakers } from '../makers'
import { makerOf, makersOf, searchModels } from '../models'
import { useGatewayActions } from '../useGatewayActions'

/** 网关: one address that gives the API keys and tools of this workspace to other programs. */
const preferences = usePreferences()
const { allowed } = useWorkspace()
/** The gateway and its models are the workspace's; a member connects applications of their own. */
const manages = computed(() => allowed('gateway.manage'))
const connects = computed(() => allowed('gateway.connect'))
const canAddApi = computed(() => allowed('accounts.manage'))
const gateway = useGateway()
const gatewayApi = useGatewayApi()
const apps = useGatewayApps()
const models = useGatewayModels()
const others = useGatewayModels('other')
const pools = usePools()
const signIn = useSignInFlow()
const now = useNow()
const actions = useGatewayActions()
const refreshingModels = ref(false)

async function refreshModels() {
  refreshingModels.value = true
  const done = await attempt(gatewayApi.refreshModels(), t('common.failed'))
  refreshingModels.value = false
  if (done) toastDone(t('gateway.modelsRefreshed', { count: done.value.models }))
}

type Tab = 'apps' | 'models' | 'requests'
const query = useQueryParam<Tab>('tab')
const tab = computed<Tab>({ get: () => query.value ?? 'apps', set: (value) => (query.value = value === 'apps' ? null : value) })

const connecting = ref(false)
const naming = ref(false)
const suggested = ref('')
const editing = ref<GatewayApp | null>(null)

const appSearch = ref('')
const appStatus = ref<'all' | 'active' | 'inactive'>('all')
const allApps = computed(() => apps.data.value ?? [])
const activeAppCount = computed(() => allApps.value.filter((a) => (a.enabled ?? true) && !a.expired).length)
const inactiveAppCount = computed(() => allApps.value.length - activeAppCount.value)
const shownApps = computed(() => {
  const words = appSearch.value.toLowerCase().split(/\s+/).filter(Boolean)
  return allApps.value.filter((app) => {
    const active = (app.enabled ?? true) && !app.expired
    if (appStatus.value === 'active' && !active) return false
    if (appStatus.value === 'inactive' && active) return false
    if (!words.length) return true
    const poolName = app.pool_id ? (pools.byId.value.get(app.pool_id)?.name ?? '') : ''
    const text = [labelText(app.name), app.key_hint, poolName].join(' ').toLowerCase()
    return words.every((w) => text.includes(w))
  })
})
const hasAppFilters = computed(() => !!appSearch.value.trim() || appStatus.value !== 'all')

const modelSearch = ref('')
const modelStatus = ref<'all' | 'enabled' | 'disabled' | 'alias'>('all')
const allModels = computed(() => models.data.value ?? [])
const enabledModelCount = computed(() => allModels.value.filter((m) => m.enabled).length)
const disabledModelCount = computed(() => allModels.value.length - enabledModelCount.value)
const aliasModelCount = computed(() => allModels.value.filter((m) => !!m.alias_of).length)
const { nameOf, iconOf } = useMakers()
const modelMaker = ref('')
const makers = computed(() => makersOf(allModels.value))
const makerPills = computed(() => [
  { value: '', label: t('gateway.pick.allMakers') },
  ...makers.value.map((m) => ({ value: m.id, label: nameOf(m.id), icon: iconOf(m.id), count: m.count })),
])
/** By name and maker as everywhere; here also by who answers, and by what stands in. */
function searched(all: readonly GatewayModel[]) {
  const some = modelMaker.value ? all.filter((m) => makerOf(m) === modelMaker.value) : all
  const words = modelSearch.value.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return some
  const named = searchModels(some, modelSearch.value, nameOf)
  const answered = some.filter((model) => {
    const text = [...(model.fallbacks ?? []), ...model.order.flatMap((s) => [s.provider, s.account_name])].join(' ').toLowerCase()
    return words.every((w) => text.includes(w))
  })
  return [...new Set([...named, ...answered])]
}
const shownModels = computed(() =>
  searched(allModels.value).filter((model) => {
    if (modelStatus.value === 'enabled') return model.enabled
    if (modelStatus.value === 'disabled') return !model.enabled
    return modelStatus.value !== 'alias' || !!model.alias_of
  }),
)
const shownOthers = computed(() => (modelStatus.value === 'all' ? searched(others.data.value ?? []) : []))
const hasModelFilters = computed(() => !!modelSearch.value.trim() || modelStatus.value !== 'all' || !!modelMaker.value)

const state = computed(() => {
  const g = gateway.data.value
  if (!g?.enabled) return { tone: 'off' as const, text: 'gateway.stopped' }
  // With a problem it still answers whoever reaches it; what is missing stands beside 谁能连.
  return { tone: g.problem ? ('warn' as const) : ('ok' as const), text: 'gateway.running' }
})
const counted = (key: string, count?: number) => [t(key), count].filter((x) => x !== undefined).join(' ')

function nameModel(name = '') {
  suggested.value = name
  naming.value = true
}
</script>

<template>
  <PageHead :title="t('nav.gateway')" :description="t('gateway.about')">
    <template v-if="gateway.data.value">
      <span class="state tp-sub"><StatusDot :tone="state.tone" />{{ t(state.text) }}</span>
      <UiSwitch
        v-if="manages"
        :model-value="gateway.data.value.enabled"
        :label="t('gateway.switch')"
        @update:model-value="(enabled) => gateway.data.value && actions.configure(gateway.data.value, { enabled })"
      />
      <UiButton v-if="connects" kind="primary" icon="plus" @click="connecting = true">{{ t('gateway.connect') }}</UiButton>
    </template>
  </PageHead>
  <AsyncState :query="gateway" :what="t('nav.gateway')">
    <div v-if="gateway.data.value" class="tp-scroll">
      <div class="addresses">
        <AddressCard icon="gate" :name="t('gateway.modelAddress')" :address="modelAddress(gateway.data.value)" :speaks="['OpenAI', 'Anthropic', 'Gemini']" :off="!gateway.data.value.enabled" />
        <AddressCard icon="mcp" :name="t('gateway.mcpAddress')" :address="mcpAddress(gateway.data.value)" :speaks="['MCP']" :off="!gateway.data.value.enabled" />
      </div>
      <ScopePicker :gateway="gateway.data.value" :editable="manages" />
      <div class="tabs">
        <Segmented
          :model-value="tab"
          :label="t('nav.gateway')"
          :options="[
            { value: 'apps', label: counted('gateway.tab.apps', apps.data.value?.length) },
            { value: 'models', label: counted('gateway.tab.models', enabledModelCount) },
            { value: 'requests', label: t('gateway.tab.requests') },
          ]"
          @update:model-value="(value) => value && (tab = value)"
        />
        <span class="tp-spacer" />
        <IconButton
          v-if="tab === 'models' && manages"
          icon="refresh"
          :label="t('gateway.refreshModels')"
          :loading="refreshingModels"
          @click="refreshModels"
        />
        <UiButton v-if="tab === 'models' && manages && allModels.length" icon="plus" @click="nameModel()">{{ t('gateway.alias') }}</UiButton>
        <FilterMenu
          v-if="(tab === 'apps' && allApps.length) || (tab === 'models' && allModels.length)"
          :groups="[viewGroup(preferences.gatewayView, (view) => (preferences.gatewayView = view))]"
        />
      </div>

      <AsyncState v-if="tab === 'apps'" :query="apps" :what="t('gateway.tab.apps')">
        <EmptyState v-if="!allApps.length" icon="gate" :title="t('gateway.noApps')" :description="t('gateway.noAppsHint')">
          <div class="empty-actions">
            <UiButton
              v-if="manages && !gateway.data.value.enabled"
              icon="power"
              @click="actions.configure(gateway.data.value, { enabled: true })"
            >
              {{ t('gateway.enableGateway') }}
            </UiButton>
            <UiButton v-if="connects" kind="primary" icon="plus" @click="connecting = true">{{ t('gateway.connect') }}</UiButton>
          </div>
        </EmptyState>
        <template v-else>
          <div v-if="allApps.length > FEW" class="bar">
            <SearchField v-model="appSearch" :label="t('gateway.searchApps')" :placeholder="t('gateway.searchAppsHint')" />
            <PillFilter
              v-model="appStatus"
              :label="t('gateway.appFilter.label')"
              :options="[
                { value: 'all', label: t('common.all'), count: allApps.length },
                { value: 'active', label: t('gateway.appFilter.active'), count: activeAppCount },
                ...(inactiveAppCount ? [{ value: 'inactive' as const, label: t('gateway.appFilter.inactive'), count: inactiveAppCount }] : []),
              ]"
            />
          </div>
          <EmptyState v-if="!shownApps.length && hasAppFilters" icon="search" :title="t('gateway.noAppsMatch')">
            <UiButton kind="link" @click="appSearch = ''; appStatus = 'all'">{{ t('gateway.clearFilters') }}</UiButton>
          </EmptyState>
          <AppCards v-else-if="preferences.gatewayView === 'cards'" :apps="shownApps" :now="now" :editable="connects" @open="(app) => (editing = app)" />
          <AppTable v-else :apps="shownApps" :now="now" :editable="connects" @open="(app) => (editing = app)" />
        </template>
      </AsyncState>

      <AsyncState v-else-if="tab === 'models'" :query="models" :what="t('gateway.tab.models')">
        <EmptyState v-if="!allModels.length" icon="key" :title="t('gateway.noModels')" :description="t('gateway.noModelsHint')">
          <div class="empty-actions">
            <UiButton v-if="canAddApi" kind="primary" icon="plus" @click="signIn.open({ kind: 'add', use: 'gateway' })">
              {{ t('gateway.addApiAccount') }}
            </UiButton>
            <UiButton v-if="manages" icon="refresh" :loading="refreshingModels" @click="refreshModels">
              {{ t('gateway.refreshModels') }}
            </UiButton>
          </div>
        </EmptyState>
        <template v-else>
          <div v-if="allModels.length > FEW" class="bar">
            <SearchField v-model="modelSearch" :label="t('gateway.searchModels')" :placeholder="t('gateway.searchModelsHint')" />
            <PillFilter
              v-model="modelStatus"
              :label="t('gateway.modelFilter.label')"
              :options="[
                { value: 'all', label: t('common.all'), count: allModels.length },
                { value: 'enabled', label: t('gateway.modelFilter.enabled'), count: enabledModelCount },
                ...(disabledModelCount ? [{ value: 'disabled' as const, label: t('gateway.modelFilter.disabled'), count: disabledModelCount }] : []),
                ...(aliasModelCount ? [{ value: 'alias' as const, label: t('gateway.modelFilter.alias'), count: aliasModelCount }] : []),
              ]"
            />
          </div>
          <PillFilter v-if="allModels.length > FEW && makers.length > 1" v-model="modelMaker" :label="t('gateway.pick.maker')" :options="makerPills" names line class="makers" />
          <EmptyState v-if="!shownModels.length && hasModelFilters" icon="search" :title="t('gateway.noModelsMatch')">
            <UiButton kind="link" @click="modelSearch = ''; modelStatus = 'all'; modelMaker = ''">{{ t('gateway.clearFilters') }}</UiButton>
          </EmptyState>
          <ModelCards v-else-if="preferences.gatewayView === 'cards'" :models="shownModels" :all-models="allModels" :editable="manages" />
          <ModelTable v-else :models="shownModels" :all-models="allModels" :editable="manages" />
        </template>
        <OtherModels v-if="shownOthers.length" :models="shownOthers" />
      </AsyncState>

      <RequestTable v-else :now="now" />
    </div>
  </AsyncState>

  <ConnectSheet v-if="gateway.data.value" v-model:open="connecting" :gateway="gateway.data.value" :manages="manages" @alias="nameModel" />
  <AppSheet v-model:app="editing" :manages="manages" />
  <AliasSheet v-model:open="naming" :suggested="suggested" />
</template>

<style scoped>
.state {
  display: flex;
  align-items: center;
  gap: 7px;
}

.addresses {
  display: grid;
  grid-template-columns: minmax(0, 4fr) minmax(0, 3fr);
  gap: 12px;
  margin-top: 8px;
}

.tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-height: 38px;
  margin: 22px 0 8px;
}

.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 6px 0 10px;
}

.makers {
  --tp-pill-height: 32px;

  margin: 0 0 10px;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

@media (max-width: 760px) {
  .addresses {
    grid-template-columns: 1fr;
  }
}
</style>
