<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'

import { usePools } from '@/features/pools/api'
import { attempt } from '@/shared/api/attempt'
import type { Schemas } from '@/shared/api/client'
import { t } from '@/shared/i18n/text'
import EmptyState from '@/shared/ui/EmptyState.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useGatewayApi, useGatewayApps, type Gateway } from '../api'
import { CLIENTS, freeName, type Client } from '../clients'
import ConnectSteps from './ConnectSteps.vue'

/** 连接应用: which one, then what to enter there. It gets a key of its own, shown only now. */
const props = defineProps<{ gateway: Gateway; /** Every key of the workspace is theirs to give; the others give a pool shared with them. */ manages: boolean }>()
const emit = defineEmits<{ alias: [name: string] }>()
const open = defineModel<boolean>('open', { required: true })

const apps = useGatewayApps()
const pools = usePools()
const api = useGatewayApi()

const client = shallowRef<Client | null>(null)
const created = shallowRef<Schemas['GatewayAppCreated'] | null>(null)
const busy = ref(false)
watch(open, (is) => {
  if (is) client.value = created.value = null
})

const nameOf = (c: Client) => c.name || t('gateway.otherApp')
const connected = computed(() => apps.data.value?.some((a) => a.id === created.value?.id && a.connected) ?? false)

const pool = computed(() => pools.data.value?.find((p) => p.use === 'gateway'))
const nothing = computed(() => !props.manages && pools.isSuccess.value && !pool.value)

async function choose(next: Client) {
  busy.value = true
  const body = { name: freeName(nameOf(next), apps.data.value ?? []), icon: next.icon, pool_id: pool.value?.id ?? null, mcp: false }
  const answer = await attempt(api.createApp(body), t('common.failed'))
  busy.value = false
  if (!answer) return
  created.value = answer.value
  client.value = next
}

function askAlias(name: string) {
  open.value = false
  emit('alias', name)
}
</script>

<template>
  <Sheet
    v-model:open="open"
    :title="client ? t('gateway.connectTo', { name: nameOf(client) }) : t('gateway.connectWhich')"
    :description="nothing ? undefined : t(!client ? 'gateway.connectHint' : client.config ? 'gateway.addText' : 'gateway.fillIn')"
    :width="600"
  >
    <EmptyState v-if="nothing" icon="pool" :title="t('gateway.noPool')" :description="t('gateway.noPoolHint')" />
    <div v-else-if="!client" class="grid" :inert="busy">
      <button v-for="c in CLIENTS" :key="c.id" type="button" @click="choose(c)">
        <Tile :icon="c.icon" size="l" />
        {{ nameOf(c) }}
      </button>
    </div>
    <ConnectSteps v-else-if="created" :app="created" :client="client" :gateway="props.gateway" :connected="connected" @alias="askAlias" />
    <template v-if="client" #footer>
      <UiButton kind="primary" wide @click="open = false">{{ t(connected ? 'common.done' : 'gateway.later') }}</UiButton>
    </template>
  </Sheet>
</template>

<style scoped>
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
