<script setup lang="ts">
import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { t } from '@/shared/i18n/text'
import { untilText } from '@/shared/lib/time'
import Tile from '@/shared/ui/Tile.vue'

import type { Instance } from '../api'
import BindingButton from './BindingButton.vue'
import WindowButtons from './WindowButtons.vue'
import WindowState from './WindowState.vue'

/** Every window: which tool, whose account, which folder and whether it runs. */
defineProps<{ windows: readonly Instance[]; now: Date; editable: boolean }>()
const emit = defineEmits<{ edit: [window: Instance] }>()
const { providerName, providerIcon } = useVendors()
const devices = useDevices()
</script>

<template>
  <table class="tp-table">
    <thead>
      <tr>
        <th>{{ t('windows.column.window') }}</th>
        <th>{{ t('windows.column.binding') }}</th>
        <th class="col-mid">{{ t('windows.column.folder') }}</th>
        <th class="col-low">{{ t('windows.column.device') }}</th>
        <th>{{ t('windows.column.state') }}</th>
        <th><span class="tp-visually-hidden">{{ t('common.more') }}</span></th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="window in windows" :key="window.id" :class="{ 'is-link': editable && window.mine }" @click="editable && window.mine && emit('edit', window)">
        <td>
          <span class="who">
            <Tile :icon="providerIcon(window.provider)" />
            <span class="words">
              <b class="tp-strong tp-ellipsis">{{ window.theirs ? t('windows.somebodys') : window.name }}</b>
              <span class="tp-sub tp-ellipsis">
                {{ providerName(window.provider) }} · {{ t(`windows.mode.${window.open_mode}`) }}
                <template v-if="window.space === 'original'"> · {{ t('windows.originalShort') }}</template>
              </span>
            </span>
          </span>
        </td>
        <td v-if="window.theirs" class="tp-sub">{{ t('windows.theirAccount') }}</td>
        <td v-else><BindingButton :window="window" :editable="editable && window.mine" /></td>
        <td class="col-mid">
          <span v-if="window.temporary" class="tp-sub" :title="window.working_dir">
            {{ window.temporary_until ? t('windows.temporary.until', { when: untilText(window.temporary_until, now) }) : t('windows.temporary.name') }}
          </span>
          <code v-else class="tp-sub">{{ window.working_dir }}</code>
        </td>
        <td class="col-low tp-sub">{{ window.device_id ? devices.byId.value.get(window.device_id)?.name : '' }}</td>
        <td><WindowState :window="window" :now="now" /></td>
        <td class="cell-actions"><WindowButtons v-if="editable && window.mine" :window="window" /></td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.who {
  display: flex;
  align-items: center;
  gap: 12px;
}

.words {
  display: grid;
  min-width: 0;
}

code {
  word-break: break-all;
}
</style>
