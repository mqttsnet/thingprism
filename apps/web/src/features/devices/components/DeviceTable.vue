<script setup lang="ts">
import { useWindowForm } from '@/features/instances/windowForm'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import IconButton from '@/shared/ui/IconButton.vue'
import { RowOf } from '@/shared/ui/row'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'

import type { Device } from '../api'
import { may } from '../rights'
import { deviceIcon } from '../icon'
import { useDeviceActions } from '../useDeviceActions'
import ToolIcons from './ToolIcons.vue'

/** Every computer: whether it is there, how it is reached and what is installed. */
defineProps<{ devices: readonly Device[]; /** How many windows on each wait for somebody. */ waiting: ReadonlyMap<string, number>; now: Date; current: string | null; editable: boolean }>()
const emit = defineEmits<{ open: [id: string] }>()
const actions = useDeviceActions()
const form = useWindowForm()

/** Of somebody else's computer that is not shared, only its name is known. */
const about = (d: Device, now: Date) =>
  [
    d.problem ? reasonText(d.problem) : d.online ? d.os : d.last_seen_at ? t('devices.offlineSince', { when: sinceText(d.last_seen_at, now) }) : t('devices.offline'),
    d.accounts ? t('accounts.accountsCount', { count: d.accounts }) : '',
  ]
    .filter(Boolean)
    .join(' · ')
</script>

<template>
  <table class="tp-table">
    <tbody>
      <tr v-for="device in devices" :key="device.id" data-testid="device-item" class="is-link" :class="{ 'is-current': device.id === current }" @click="emit('open', device.id)">
        <td>
          <button type="button" class="who" @click.stop="emit('open', device.id)">
            <Tile :icon="deviceIcon(device)" />
            <span class="words">
              <b class="tp-strong tp-ellipsis">{{ device.name }}</b>
              <span class="tp-sub about"><StatusDot :tone="device.problem ? 'warn' : device.online ? 'ok' : 'off'" />{{ about(device, now) }}</span>
            </span>
            <span v-if="waiting.get(device.id)" class="tp-tag tp-warn">{{ t('devices.waiting', { count: waiting.get(device.id)! }) }}</span>
          </button>
        </td>
        <td class="col-mid tp-sub">
          {{ device.is_this ? t('devices.thisOne') : device.online ? '' : t('devices.unreachable') }}
        </td>
        <td class="col-low"><ToolIcons :device="device" /></td>
        <td class="cell-actions">
          <div @click.stop>
            <RowOf :name="device.name">
              <IconButton v-if="editable && device.online && !device.container && may(device, 'run')" icon="plus" :label="t('terminal.newWindow')" @click="form.createOn(device.id)" />
              <IconButton v-if="editable && device.online && may(device, 'manage')" icon="radar" :label="t('devices.scan')" @click="actions.scan(device)" />
              <IconButton icon="next" :label="t('common.details')" @click="emit('open', device.id)" />
            </RowOf>
          </div>
        </td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.who {
  display: flex;
  align-items: center;
  gap: 12px;
  max-width: 100%;
  text-align: left;
}

.words {
  display: grid;
  min-width: 0;
}

.about {
  display: flex;
  align-items: center;
  gap: 7px;
}
</style>
