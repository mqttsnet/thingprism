<script setup lang="ts">
import { computed } from 'vue'

import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import type { Device } from '@/features/devices/api'
import { may, readyDevices } from '@/features/devices/rights'
import { useInstances, type Instance } from '@/features/instances/api'
import { sourceText } from '@/features/instances/bindings'
import { isLive, isOpen, STATE_TONES } from '@/features/instances/state'
import { useWindowActions } from '@/features/instances/useWindowActions'
import { useWindowForm } from '@/features/instances/windowForm'
import { usePools } from '@/features/pools/api'
import { t } from '@/shared/i18n/text'
import AsyncState from '@/shared/ui/AsyncState.vue'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useTerminal } from '../useTerminal'

/** What runs on one computer, who waits first: see it, approve, stop, or open another one there. */
const props = defineProps<{ device: Device; editable: boolean }>()
const windows = useInstances()
const accounts = useAccounts()
const pools = usePools()
const { providerName, providerIcon } = useVendors()
const actions = useWindowActions()
const form = useWindowForm()
const terminal = useTerminal()

const rank = (w: Instance) => (w.state === 'waiting' ? 0 : isLive(w) ? 1 : 2)
const rows = computed(() => (windows.data.value ?? []).filter((w) => w.device_id === props.device.id).sort((a, b) => rank(a) - rank(b)))
const usable = computed(() => props.editable && may(props.device, 'run'))
/** On, and nothing in the way of opening something there. */
const ready = computed(() => usable.value && readyDevices([props.device], 'run').length > 0)
/** A desktop app has no terminal: what it shows is only on that computer. */
const unseen = computed(() => !props.device.is_this && rows.value.some((w) => isOpen(w) && !w.screen && !w.theirs))

function factsOf(w: Instance): string {
  const who = w.theirs ? '' : sourceText(w, accounts.byId.value, pools.byId.value)
  return [t(`windows.state.${w.state}`), w.theirs ? providerName(w.provider) : who].filter(Boolean).join(' · ')
}
</script>

<template>
  <DrawerSection v-if="!device.container" :title="t('terminal.windows')">
    <AsyncState :query="windows" :what="t('terminal.windows')">
      <div v-for="w in rows" :key="w.id" class="row" data-testid="device-window">
        <Tile :icon="providerIcon(w.provider)" size="s" />
        <span class="words">
          <b>{{ w.theirs ? t('terminal.theirs') : w.name }}</b>
          <span class="tp-sub"><StatusDot :tone="STATE_TONES[w.state]" /> {{ factsOf(w) }}</span>
        </span>
        <template v-if="usable && w.mine && !w.theirs">
          <RowOf :name="w.name">
            <UiButton v-if="isOpen(w) && w.screen" size="s" @click="terminal.open(w)">{{ t(w.state === 'waiting' ? 'terminal.approve' : 'terminal.look') }}</UiButton>
            <IconButton v-else-if="isOpen(w) && device.is_this" icon="open" :label="t('windows.action.show')" @click="actions.focus(w)" />
            <IconButton v-if="isOpen(w)" icon="stop" :label="t('windows.action.stop')" @click="actions.stop(w)" />
            <IconButton v-else-if="w.state === 'stopped' && ready" icon="play" :label="t('windows.action.start')" @click="actions.start(w)" />
          </RowOf>
        </template>
      </div>
      <p v-if="!rows.length" class="tp-sub">{{ t('terminal.noWindows') }}</p>
      <p v-if="unseen" class="tp-sub note">{{ t('terminal.unseen') }}</p>
      <UiButton v-if="ready" size="s" icon="plus" class="new" @click="form.createOn(device.id)">{{ t('terminal.newWindow') }}</UiButton>
    </AsyncState>
  </DrawerSection>
</template>

<style scoped>
.row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 50px;
}

.words {
  display: grid;
  flex: 1;
  min-width: 0;
}

b {
  overflow: hidden;
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.words .tp-sub {
  display: flex;
  align-items: center;
  gap: 6px;
}

.note,
.new {
  margin-top: 10px;
}
</style>
