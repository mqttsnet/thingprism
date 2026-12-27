<script setup lang="ts">
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'

import type { Device } from '../api'
import { may } from '../rights'
import { deviceIcon, ROUTE_ICONS, routeText } from '../routesText'
import { useDeviceActions } from '../useDeviceActions'
import ToolIcons from './ToolIcons.vue'

/** Every computer: whether it is there, how it is reached and what is installed. */
defineProps<{ devices: readonly Device[]; now: Date; current: string | null; editable: boolean }>()
const emit = defineEmits<{ open: [id: string] }>()
const actions = useDeviceActions()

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
      <tr v-for="device in devices" :key="device.id" class="is-link" :class="{ 'is-current': device.id === current }" @click="emit('open', device.id)">
        <td>
          <button type="button" class="who" @click.stop="emit('open', device.id)">
            <Tile :icon="deviceIcon(device)" />
            <span class="words">
              <b class="tp-strong tp-ellipsis">{{ device.name }}</b>
              <span class="tp-sub about"><StatusDot :tone="device.problem ? 'warn' : device.online ? 'ok' : 'off'" />{{ about(device, now) }}</span>
            </span>
          </button>
        </td>
        <td class="col-mid tp-sub">
          <span v-if="device.online && device.route" class="route"><Icon :name="ROUTE_ICONS[device.route]" :size="16" />{{ routeText(device) }}</span>
          <template v-else>{{ device.online ? '' : t('devices.unreachable') }}</template>
        </td>
        <td class="col-low"><ToolIcons :device="device" /></td>
        <td class="cell-actions">
          <div @click.stop>
            <IconButton v-if="editable && device.online && may(device, 'manage')" icon="radar" :label="t('devices.scan')" @click="actions.scan(device)" />
            <IconButton icon="next" :label="t('common.details')" @click="emit('open', device.id)" />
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

.about,
.route {
  display: flex;
  align-items: center;
  gap: 7px;
}
</style>
