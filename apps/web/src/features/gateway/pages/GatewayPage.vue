<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { useNow } from '@/shared/lib/useNow'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import { toastDone } from '@/shared/ui/toast'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useGateway, useGatewayApi, useGatewayApps, useGatewayModels, type GatewayApp } from '../api'
import { mcpAddress, modelAddress } from '../clients'
import AddressCard from '../components/AddressCard.vue'
import AliasSheet from '../components/AliasSheet.vue'
import AppSheet from '../components/AppSheet.vue'
import AppTable from '../components/AppTable.vue'
import ConnectSheet from '../components/ConnectSheet.vue'
import ModelTable from '../components/ModelTable.vue'
import RequestTable from '../components/RequestTable.vue'
import ScopePicker from '../components/ScopePicker.vue'
import { useGatewayActions } from '../useGatewayActions'

/** 网关: one address that gives the API keys and tools of this workspace to other programs. */
const { allowed } = useWorkspace()
/** The gateway and its models are the workspace's; a member connects applications of their own. */
const manages = computed(() => allowed('gateway.manage'))
const connects = computed(() => allowed('gateway.connect'))
const gateway = useGateway()
const gatewayApi = useGatewayApi()
const apps = useGatewayApps()
const models = useGatewayModels()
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
        <AddressCard icon="gate" :name="t('gateway.modelAddress')" :address="modelAddress(gateway.data.value)" :speaks="['OpenAI', 'Responses', 'Anthropic']" :off="!gateway.data.value.enabled" />
        <AddressCard icon="mcp" :name="t('gateway.mcpAddress')" :address="mcpAddress(gateway.data.value)" :speaks="['MCP']" :off="!gateway.data.value.enabled" />
      </div>
      <ScopePicker :gateway="gateway.data.value" :editable="manages" />
      <div class="tabs">
        <Segmented
          :model-value="tab"
          :label="t('nav.gateway')"
          :options="[
            { value: 'apps', label: counted('gateway.tab.apps', apps.data.value?.length) },
            { value: 'models', label: counted('gateway.tab.models', models.data.value?.filter((m) => m.enabled).length) },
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
        <UiButton v-if="tab === 'models' && manages && models.data.value?.length" icon="plus" @click="nameModel()">{{ t('gateway.alias') }}</UiButton>
      </div>

      <AsyncState v-if="tab === 'apps'" :query="apps" :what="t('gateway.tab.apps')">
        <EmptyState v-if="!apps.data.value?.length" icon="gate" :title="t('gateway.noApps')" :description="t('gateway.noAppsHint')" />
        <AppTable v-else :apps="apps.data.value" :now="now" :editable="connects" @open="(app) => (editing = app)" />
      </AsyncState>
      <AsyncState v-else-if="tab === 'models'" :query="models" :what="t('gateway.tab.models')">
        <EmptyState v-if="!models.data.value?.length" icon="key" :title="t('gateway.noModels')" :description="t('gateway.noModelsHint')" />
        <ModelTable v-else :models="models.data.value" :editable="manages" />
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
  align-items: center;
  min-height: 38px;
  margin: 22px 0 6px;
}

@media (max-width: 760px) {
  .addresses {
    grid-template-columns: 1fr;
  }
}
</style>
