<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'

import { useVendors } from '@/features/accounts/vendors'
import type { Device } from '@/features/devices/api'
import CliSwitchSheet from '@/features/devices/components/CliSwitchSheet.vue'
import { useComputers } from '@/features/devices/useComputers'
import { usePools } from '@/features/pools/api'
import { attempt } from '@/shared/api/attempt'
import type { Schemas } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import EmptyState from '@/shared/ui/EmptyState.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useGatewayApi, useGatewayApps, type Gateway } from '../api'
import { CLIENTS, freeName, poolFor, type Client } from '../clients'
import ConnectSteps from './ConnectSteps.vue'

/** 连接应用: which one, then what to enter there. It gets a key of its own, made when it is asked for and shown only then. */
const props = defineProps<{ gateway: Gateway; /** Every key of the workspace is theirs to give; the others give a pool shared with them. */ manages: boolean }>()
const emit = defineEmits<{ alias: [name: string] }>()
const open = defineModel<boolean>('open', { required: true })

const apps = useGatewayApps()
const pools = usePools()
const api = useGatewayApi()
const { providerById } = useVendors()
const { ready } = useComputers('run')

const client = shallowRef<Client | null>(null)
const created = shallowRef<Schemas['GatewayAppCreated'] | null>(null)
const busy = ref(false)
watch(open, (is) => {
  if (is) client.value = created.value = null
})

const nameOf = (c: Client) => c.name || t('gateway.otherApp')
const connected = computed(() => apps.data.value?.some((a) => a.id === created.value?.id && a.connected) ?? false)

const pool = computed(() => poolFor(pools.data.value ?? [], props.manages))
const nothing = computed(() => !props.manages && pools.isSuccess.value && !pool.value)

/** Nothing is made by looking: whoever closes this again leaves no key behind. */
async function makeKey() {
  const next = client.value
  if (!next || busy.value) return
  busy.value = true
  const body = { name: freeName(nameOf(next), apps.data.value ?? []), icon: next.icon, pool_id: pool.value?.id ?? null, mcp: false }
  const answer = await attempt(api.createApp(body), t('common.failed'))
  busy.value = false
  if (answer && client.value === next) created.value = answer.value
}

/** A tool on one's own computer can be set up from here, as on the page of the computers. */
const tool = computed(() => (client.value?.config ? providerById.value.get(client.value.id) : undefined))
const computers = computed(() => {
  const id = tool.value?.id
  return id && tool.value?.cli_switch_protocols?.length ? ready.value.filter((d) => d.own && d.tools.some((x) => x.provider === id && x.mode === 'cli')) : []
})
const setUpOn = shallowRef<Device | null>(null)
const settingUp = computed({ get: () => !!setUpOn.value, set: (is) => is || (setUpOn.value = null) })
const byHand = ref(false)
const steps = computed(() => !computers.value.length || byHand.value || !!created.value)
watch(client, () => (byHand.value = false))
function isSetUp() {
  open.value = false
  void apps.refetch()
}

const description = computed(() => {
  const to = client.value
  if (nothing.value || (to && !steps.value)) return undefined
  if (!to) return t('gateway.connectHint')
  if (to.config && !created.value) return t('gateway.keyFirst')
  return to.file ? t('gateway.addTo', { file: to.file }) : t(to.config ? 'gateway.addText' : 'gateway.fillIn')
})

function askAlias(name: string) {
  open.value = false
  emit('alias', name)
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="client ? t('gateway.connectTo', { name: nameOf(client) }) : t('gateway.connectWhich')"
    :description="description"
    :width="740"
  >
    <EmptyState v-if="nothing" icon="pool" :title="t('gateway.noPool')" :description="t('gateway.noPoolHint')" />
    <div v-else-if="!client" class="grid">
      <button v-for="c in CLIENTS" :key="c.id" type="button" @click="client = c">
        <Tile :icon="c.icon" size="l" />
        {{ nameOf(c) }}
      </button>
    </div>
    <template v-else>
      <template v-if="computers.length && !created">
        <SettingRow v-for="computer in computers" :key="computer.id" icon="pc" :title="computer.name" :description="t('gateway.setUp.hint', { tool: nameOf(client) })">
          <UiButton kind="primary" size="s" @click="setUpOn = computer">{{ t('gateway.setUp.do') }}</UiButton>
        </SettingRow>
        <UiButton kind="link" :icon="byHand ? 'down' : 'next'" :aria-expanded="byHand" class="by-hand" @click="byHand = !byHand">{{ t('gateway.setUp.byHand') }}</UiButton>
      </template>
      <ConnectSteps v-if="steps" :app="created" :client="client" :gateway="props.gateway" :connected="connected" :busy="busy" @alias="askAlias" @key="makeKey" />
    </template>
    <template v-if="client" #footer>
      <UiButton v-if="created" kind="primary" wide @click="open = false">{{ t(connected ? 'common.done' : 'gateway.later') }}</UiButton>
      <UiButton v-else wide icon="back" @click="client = null">{{ t('gateway.otherOne') }}</UiButton>
    </template>
  </Sheet>
  <CliSwitchSheet v-if="setUpOn" v-model:open="settingUp" :device="setUpOn" :provider="tool ?? null" @switched="isSetUp" />
</template>

<style scoped>
.by-hand {
  justify-self: start;
  margin-top: 10px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(98px, 1fr));
  gap: 6px;
  margin-top: 14px;
}

button {
  display: grid;
  gap: 7px;
  justify-items: center;
  align-content: start;
  padding: 14px 4px 10px;
  border-radius: var(--tp-radius-card);
  font-size: 12.5px;
  text-align: center;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    background-color 0.16s;
}

button:hover {
  --tp-inset: var(--tp-surface);

  background: var(--tp-soft);
}

button:active {
  transform: scale(0.97);
  transition-duration: 0.06s;
}
</style>
