<script setup lang="ts">
import { computed, ref, watch, watchEffect } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { useInstances } from '@/features/instances/api'
import { sourceText } from '@/features/instances/bindings'
import { isOpen, STATE_TONES } from '@/features/instances/state'
import { usePools } from '@/features/pools/api'
import type { ApiError } from '@/shared/api/client'
import { errorText } from '@/shared/api/client'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import Banner from '@/shared/ui/Banner.vue'
import Sheet from '@/shared/ui/Sheet.vue'
import StatusDot, { type Tone } from '@/shared/ui/StatusDot.vue'
import TextField from '@/shared/ui/TextField.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { forReader } from '../reader'
import type { ScreenState } from '../stream'
import type { ScreenKey } from '../typing'
import { useTerminal } from '../useTerminal'
import LastWords from './LastWords.vue'
import SeenByNote from './SeenByNote.vue'
import TerminalView from './TerminalView.vue'

/** 看画面: the terminal of a window with a few keys and a line to write, for a phone or an input method. */
defineProps<{ workspaceId: string }>()
const flow = useTerminal()
const windows = useInstances()
const accounts = useAccounts()
const pools = usePools()
const devices = useDevices()
const { providerName, providerIcon } = useVendors()

const open = computed({ get: () => flow.windowId !== null, set: (is) => is || flow.close() })
const id = useLast(() => flow.windowId ?? undefined)
const window = computed(() => windows.data.value?.find((w) => w.id === id.value))
const view = ref<InstanceType<typeof TerminalView> | null>(null)

const state = ref<ScreenState>('connecting')
const why = ref<ApiError>()
/** It may still be starting. Once it has been open its picture stays, also after its end. */
const begun = ref(false)
watch(id, () => {
  state.value = 'connecting'
  why.value = undefined
  begun.value = false
})
watchEffect(() => {
  if (window.value && isOpen(window.value)) begun.value = true
})
function onState(next: ScreenState, reason?: ApiError) {
  state.value = next
  why.value = reason
}

/** Facts beside each other: which tool, on which computer, with whose account. */
const facts = computed(() => {
  const w = window.value
  if (!w) return ''
  const device = w.device_id ? devices.byId.value.get(w.device_id) : undefined
  return [providerName(w.provider), device?.name, sourceText(w, accounts.byId.value, pools.byId.value)].filter(Boolean).join(' · ')
})
const TONES: Record<ScreenState, Tone> = { connecting: 'busy', open: 'ok', lost: 'warn', ended: 'off', refused: 'error' }
/** It did not open at all: there is no screen, only what the program said about it. */
const failed = computed(() => !begun.value && window.value?.state === 'failed')
const shown = computed(() =>
  begun.value || !window.value
    ? { tone: TONES[state.value], text: t(`terminal.state.${state.value}`) }
    : { tone: STATE_TONES[window.value.state], text: t(`windows.state.${window.value.state}`) },
)
const usable = computed(() => state.value === 'open' || state.value === 'lost')

/** What a program asks for most, for whoever has no such key at hand. */
const KEYS: readonly { key: ScreenKey; name: string }[] = [
  { key: 'enter', name: 'Enter' },
  { key: 'up', name: '↑' },
  { key: 'down', name: '↓' },
  { key: 'tab', name: 'Tab' },
  { key: 'escape', name: 'Esc' },
  { key: 'ctrl_c', name: 'Ctrl C' },
]

const line = ref('')
async function send() {
  if (line.value && (await view.value?.say(line.value))) line.value = ''
}
const field = ref<InstanceType<typeof TextField> | null>(null)
</script>

<template>
  <Sheet v-model:open="open" :label="t('terminal.label', { name: window?.name ?? '' })" :width="1140" class="terminal-sheet">
    <template #header="{ titleId }">
      <div class="who">
        <Tile :icon="providerIcon(window?.provider)" />
        <div class="words">
          <h2 :id="titleId">{{ window?.name ?? t('terminal.title') }}</h2>
          <span class="tp-sub">{{ facts }}</span>
        </div>
        <span class="tp-sub state" role="status" data-testid="terminal-state"><StatusDot :tone="shown.tone" />{{ shown.text }}</span>
      </div>
    </template>

    <Banner v-if="!begun && window?.state_reason" icon="warn" class="why" role="alert">{{ reasonText(window.state_reason) }}</Banner>
    <Banner v-else-if="state === 'refused' || (why && state === 'lost')" icon="warn" class="why" role="alert">
      {{ errorText(why, t('terminal.notShown')) }}
      <template v-if="state === 'refused'" #action><UiButton size="s" @click="view?.again()">{{ t('common.retry') }}</UiButton></template>
    </Banner>
    <TerminalView v-if="id && begun" :key="id" ref="view" :workspace-id="workspaceId" :window-id="id" :name="window?.name ?? ''" class="view" @state="onState" @leave="field?.focus()" />
    <LastWords v-else-if="id && failed" :key="`${id}/${window?.trace_id}`" :workspace-id="workspaceId" :window-id="id" />
    <div v-else class="view empty" />

    <div v-if="!failed" class="keys">
      <div class="group" role="group" :aria-label="t('terminal.keys')">
        <UiButton v-for="{ key, name } in KEYS" :key="key" size="s" :disabled="!usable" @click="view?.key(key)">{{ name }}</UiButton>
      </div>
      <span class="tp-sub reader" :title="t('terminal.readerHint')">{{ t('terminal.reader') }}<UiSwitch v-model="forReader" :label="t('terminal.reader')" /></span>
    </div>
    <form v-if="!failed" class="line" @submit.prevent="send">
      <TextField ref="field" v-model="line" :label="t('terminal.say')" hide-label :placeholder="t('terminal.say')" />
      <UiButton type="submit" :disabled="!usable || !line">{{ t('terminal.send') }}</UiButton>
    </form>
    <SeenByNote v-if="!failed" :workspace-id="workspaceId" :device="window?.device_id ? devices.byId.value.get(window.device_id) : undefined" />
  </Sheet>
</template>

<style scoped>
.who {
  display: flex;
  align-items: center;
  gap: 12px;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

h2 {
  font-size: 18px;
  font-weight: 650;
}

.state {
  display: flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}

.why {
  margin: 12px 0 0;
}

.view {
  height: min(56dvh, 560px);
  margin-top: 14px;
}

.empty {
  border-radius: var(--tp-radius-card);
  background: var(--tp-soft);
}

.keys,
.group,
.reader {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.keys {
  justify-content: space-between;
  margin-top: 10px;
}

.line :deep(button) {
  height: 42px;
}

.line {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  gap: 8px;
  margin-bottom: 8px;
}
</style>
