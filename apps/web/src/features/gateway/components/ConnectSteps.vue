<script setup lang="ts">
import { ref } from 'vue'

import type { Schemas } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import { useIntervalFn } from '@/shared/lib/useIntervalFn'
import CopyRow from '@/shared/ui/CopyRow.vue'
import Icon from '@/shared/ui/Icon.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'
import { useGatewayApps, useGatewayModels, type Gateway } from '../api'
import { baseAddress, curlSnippet, mcpAddress, modelAddress, type Client } from '../clients'
import { useGatewayActions } from '../useGatewayActions'

/** What to enter in the application, until its first request arrives. */
const props = defineProps<{ app: Schemas['GatewayAppCreated']; client: Client; gateway: Gateway; connected: boolean }>()
const emit = defineEmits<{ alias: [name: string] }>()

const apps = useGatewayApps()
const models = useGatewayModels()
const actions = useGatewayActions()

const LOOK_EVERY_MS = 2_000
useIntervalFn(() => !props.connected && void apps.refetch(), LOOK_EVERY_MS)

const mcp = ref(props.app.mcp)
async function setMcp(on: boolean) {
  mcp.value = on
  if (!(await actions.changeApp(props.app, { mcp: on }))) mcp.value = !on
}

const example = () => models.data.value?.find((m) => m.enabled)?.name
const needsAlias = () => props.client.alias && models.data.value && !models.data.value.some((m) => m.name === props.client.alias)
</script>

<template>
  <template v-if="client.config">
    <CopyRow :name="t('gateway.config')" :value="client.config(baseAddress(gateway), app.key)" multiline />
    <CopyRow :name="t('gateway.key')" :value="app.key" />
  </template>
  <template v-else>
    <CopyRow :name="t('gateway.address')" :value="modelAddress(gateway)" />
    <CopyRow :name="t('gateway.key')" :value="app.key" />
    <CopyRow v-if="example()" :name="t('gateway.column.model')" :value="example()!" />
    <CopyRow :name="t('gateway.curlTest')" :value="curlSnippet(modelAddress(gateway), app.key, example())" multiline />
  </template>
  <p class="tp-sub once">{{ t('gateway.keyOnce') }}</p>
  <SettingRow :title="t('gateway.offerMcp')" :description="mcp ? mcpAddress(gateway) : t('gateway.offerMcpHint')" dense>
    <UiSwitch :model-value="mcp" :label="t('gateway.offerMcp')" @update:model-value="setMcp" />
  </SettingRow>
  <SettingRow v-if="needsAlias()" :title="t('gateway.aliasNeeded', { name: client.alias! })" :description="t('gateway.aliasNeededHint')" dense>
    <UiButton size="s" @click="emit('alias', client.alias!)">{{ t('gateway.alias') }}</UiButton>
  </SettingRow>
  <p v-if="!gateway.enabled" class="tp-sub tp-warn once">{{ t('gateway.offHint') }}</p>
  <p class="waiting" :class="{ connected }" role="status">
    <Icon v-if="connected" name="check" :size="16" />
    <StatusDot v-else tone="busy" />
    {{ t(connected ? 'gateway.connected' : 'gateway.waiting') }}
  </p>
</template>

<style scoped>
.once {
  margin-top: 8px;
}

.waiting {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-top: 16px;
  color: var(--tp-text-muted);
  font-size: 13px;
}

.connected {
  color: var(--tp-success);
}
</style>
