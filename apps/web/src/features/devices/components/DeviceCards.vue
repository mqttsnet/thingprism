<script setup lang="ts">
import { useWindowForm } from '@/features/instances/windowForm'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { sinceText } from '@/shared/lib/time'
import IconButton from '@/shared/ui/IconButton.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Device } from '../api'
import { deviceIcon } from '../icon'
import { may } from '../rights'
import { useDeviceActions } from '../useDeviceActions'
import ToolIcons from './ToolIcons.vue'

/** Card grid for computers: status, OS, installed tools, waiting windows and direct actions. */
defineProps<{
  devices: readonly Device[]
  waiting: ReadonlyMap<string, number>
  now: Date
  current: string | null
  editable: boolean
}>()
const emit = defineEmits<{ open: [id: string] }>()
const actions = useDeviceActions()
const form = useWindowForm()

const about = (d: Device, now: Date) =>
  [
    d.problem
      ? reasonText(d.problem)
      : d.online
        ? d.os
        : d.last_seen_at
          ? t('devices.offlineSince', { when: sinceText(d.last_seen_at, now) })
          : t('devices.offline'),
    d.accounts ? t('accounts.accountsCount', { count: d.accounts }) : '',
  ]
    .filter(Boolean)
    .join(' · ')
</script>

<template>
  <ul class="cards">
    <li
      v-for="device in devices"
      :key="device.id"
      data-testid="device-item"
      class="card"
      :class="{ active: device.id === current, off: !device.online }"
      @click="emit('open', device.id)"
    >
      <div class="head">
        <Tile :icon="deviceIcon(device)" />
        <div class="title-block">
          <span class="name-row">
            <b class="tp-strong tp-ellipsis">{{ device.name }}</b>
            <span v-if="device.is_this" class="tp-tag">{{ t('devices.thisOne') }}</span>
          </span>
          <span class="tp-sub about">
            <StatusDot :tone="device.problem ? 'warn' : device.online ? 'ok' : 'off'" />
            <span class="tp-ellipsis">{{ about(device, now) }}</span>
          </span>
        </div>
        <span v-if="waiting.get(device.id)" class="tp-tag tp-warn">{{ t('devices.waiting', { count: waiting.get(device.id)! }) }}</span>
      </div>

      <div class="tools-row">
        <span class="tp-sub label">{{ t('devices.installed') }}</span>
        <ToolIcons :device="device" />
      </div>

      <div class="foot" @click.stop>
        <div class="foot-actions">
          <UiButton
            v-if="editable && device.online && !device.container && may(device, 'run')"
            size="s"
            icon="plus"
            @click="form.createOn(device.id)"
          >
            {{ t('terminal.newWindow') }}
          </UiButton>
          <IconButton
            v-if="editable && device.online && may(device, 'manage')"
            icon="radar"
            :label="t('devices.scan')"
            @click="actions.scan(device)"
          />
        </div>
        <UiButton size="s" kind="link" icon="next" @click="emit('open', device.id)">{{ t('common.details') }}</UiButton>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(304px, 100%), 1fr));
  gap: 12px;
  padding: 6px 2px 14px;
}

.card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 15px 16px 12px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  cursor: pointer;
  transition:
    border-color 0.16s,
    box-shadow 0.16s;
  content-visibility: auto;
  contain-intrinsic-size: auto 176px;
}

.card:hover {
  border-color: var(--tp-text-faint);
}

.card.active {
  border-color: var(--tp-secondary);
  box-shadow: var(--tp-raised-shadow);
}

.card.off {
  background: color-mix(in srgb, var(--tp-surface) 92%, var(--tp-soft));
}

.head {
  display: flex;
  align-items: flex-start;
  gap: 11px;
}

.title-block {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 3px;
}

.name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.about {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
}

.tools-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 11px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.label {
  flex: none;
  font-size: 12px;
}

.foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--tp-border);
}

.foot-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
</style>
