<script setup lang="ts">
import { useAccounts } from '@/features/accounts/api'
import { useVendors } from '@/features/accounts/vendors'
import { useDevices } from '@/features/devices/api'
import { useProxies } from '@/features/proxies/api'
import { t } from '@/shared/i18n/text'
import { shortPath } from '@/shared/lib/path'
import { untilText } from '@/shared/lib/time'
import Icon from '@/shared/ui/Icon.vue'
import Tile from '@/shared/ui/Tile.vue'

import type { Instance } from '../api'
import { isLive } from '../state'
import BindingButton from './BindingButton.vue'
import WindowButtons from './WindowButtons.vue'
import WindowState from './WindowState.vue'

/** Card grid for work windows: tool, bound account/pool, workspace folder, computer, live state and actions. */
defineProps<{ windows: readonly Instance[]; now: Date; editable: boolean }>()
const emit = defineEmits<{ edit: [window: Instance] }>()
const { providerName, providerIcon } = useVendors()
const devices = useDevices()
const accounts = useAccounts()
const proxies = useProxies()

function cutOf(window: Instance): 'down' | 'changed' | undefined {
  const account = window.active_account_id ?? window.account_id
  const id = window.proxy_id ?? (account ? accounts.byId.value.get(account)?.proxy_id : undefined)
  const state = id ? proxies.byId.value.get(id)?.state : undefined
  return state === 'down' || state === 'changed' ? state : undefined
}
</script>

<template>
  <ul class="cards">
    <li
      v-for="window in windows"
      :key="window.id"
      class="card"
      :class="{
        clickable: editable && window.mine,
        live: isLive(window),
        warn: window.state === 'failed' || window.state === 'waiting' || !!cutOf(window),
      }"
      @click="editable && window.mine && emit('edit', window)"
    >
      <div class="head">
        <Tile :icon="providerIcon(window.provider)" />
        <div class="title-block">
          <b class="tp-strong tp-ellipsis">{{ window.theirs ? t('terminal.theirs') : window.name }}</b>
          <span class="tp-sub tp-ellipsis sub">
            {{ providerName(window.provider) }} · {{ t(`windows.mode.${window.open_mode}`) }}
            <template v-if="window.space === 'original'"> · {{ t('windows.originalShort') }}</template>
          </span>
        </div>
        <div class="state-slot">
          <WindowState :window="window" :now="now" :cut="cutOf(window)" />
        </div>
      </div>

      <div class="binding" @click.stop>
        <span class="tp-sub label">{{ t('windows.column.binding') }}</span>
        <span v-if="window.theirs" class="tp-sub">{{ t('windows.theirAccount') }}</span>
        <BindingButton v-else :window="window" :editable="editable && window.mine" />
      </div>

      <div class="meta">
        <span class="meta-item tp-sub" :title="window.working_dir">
          <Icon name="folder" :size="14" />
          <span v-if="window.temporary" class="tp-ellipsis">
            {{ window.temporary_until ? t('windows.temporary.until', { when: untilText(window.temporary_until, now) }) : t('windows.temporary.name') }}
          </span>
          <code v-else class="tp-ellipsis">{{ shortPath(window.working_dir) }}</code>
        </span>
        <span v-if="window.device_id && devices.byId.value.get(window.device_id)" class="meta-item tp-sub">
          <Icon name="pc" :size="14" />
          <span class="tp-ellipsis">{{ devices.byId.value.get(window.device_id)?.name }}</span>
        </span>
      </div>

      <div v-if="editable && window.mine" class="foot" @click.stop>
        <WindowButtons :window="window" />
      </div>
    </li>
  </ul>
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(308px, 100%), 1fr));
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
  transition:
    border-color 0.16s,
    box-shadow 0.16s;
  content-visibility: auto;
  contain-intrinsic-size: auto 200px;
}

.card.clickable {
  cursor: pointer;
}

.card.clickable:hover {
  border-color: var(--tp-text-faint);
}

.card.live {
  border-color: color-mix(in srgb, var(--tp-success) 38%, var(--tp-border));
}

.card.warn {
  border-color: color-mix(in srgb, var(--tp-warning) 48%, var(--tp-border));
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
  gap: 2px;
}

.sub {
  font-size: 12px;
}

.state-slot {
  flex: none;
}

.binding {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 11px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.label {
  flex: none;
  font-size: 12px;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
}

.meta-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  max-width: 100%;
  font-size: 12.5px;
}

.meta-item code {
  font-size: 12px;
}

.foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--tp-border);
}
</style>
