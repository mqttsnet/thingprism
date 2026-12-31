<script setup lang="ts">
import { computed } from 'vue'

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
import BindingButton from './BindingButton.vue'
import WindowButtons from './WindowButtons.vue'
import WindowState from './WindowState.vue'

/** Card grid for work windows: tool, bound account/pool, workspace folder, computer, live state and actions. */
defineProps<{ windows: readonly Instance[]; now: Date; editable: boolean; pointed?: string | null }>()
const emit = defineEmits<{ edit: [window: Instance] }>()
const { providerName, providerIcon } = useVendors()
const devices = useDevices()
const accounts = useAccounts()
const proxies = useProxies()

/** With one computer it goes without saying. */
const several = computed(() => (devices.data.value?.length ?? 0) > 1)
const computerOf = (window: Instance) => (window.device_id ? devices.byId.value.get(window.device_id)?.name : undefined)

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
        warn: window.state === 'failed' || window.state === 'waiting' || !!cutOf(window),
      }"
      :data-window="window.id"
      :aria-current="window.id === pointed || undefined"
      @click="editable && window.mine && emit('edit', window)"
    >
      <div class="head">
        <Tile :icon="providerIcon(window.provider)" />
        <component :is="editable && window.mine ? 'button' : 'div'" class="open title-block" @click.stop="editable && window.mine && emit('edit', window)">
          <b class="tp-strong tp-ellipsis">{{ window.theirs ? t('terminal.theirs') : window.name }}</b>
          <span class="tp-sub tp-ellipsis">
            {{ providerName(window.provider) }} · {{ t(`windows.mode.${window.open_mode}`) }}
            <template v-if="window.space === 'original'"> · {{ t('windows.originalShort') }}</template>
          </span>
        </component>
      </div>

      <span v-if="window.theirs" class="tp-sub">{{ t('windows.theirAccount') }}</span>
      <BindingButton v-else :window="window" :editable="editable && window.mine" class="binding" />

      <div class="meta tp-sub">
        <span class="meta-item" :title="window.working_dir">
          <Icon name="folder" :size="14" />
          <span v-if="window.temporary" class="tp-ellipsis">
            {{ window.temporary_until ? t('windows.temporary.until', { when: untilText(window.temporary_until, now) }) : t('windows.temporary.name') }}
          </span>
          <code v-else class="tp-ellipsis">{{ shortPath(window.working_dir) }}</code>
        </span>
        <span v-if="several && computerOf(window)" class="meta-item">
          <Icon name="pc" :size="14" />
          <span class="tp-ellipsis" :title="computerOf(window)">{{ computerOf(window) }}</span>
        </span>
      </div>

      <div class="foot">
        <div class="how"><WindowState :window="window" :now="now" :cut="cutOf(window)" /></div>
        <WindowButtons v-if="editable && window.mine" :window="window" />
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

.card.warn {
  border-color: color-mix(in srgb, var(--tp-warning) 48%, var(--tp-border));
}

.card[aria-current] {
  border-color: var(--tp-secondary);
  box-shadow: 0 0 0 1px var(--tp-secondary);
}

.head {
  display: flex;
  align-items: flex-start;
  gap: 11px;
}

/* The whole card opens it; this is the way in for the keyboard. */
.open {
  text-align: left;
}

.title-block {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.binding {
  max-width: none;
}

.meta {
  display: flex;
  align-items: center;
  gap: 14px;
}

.meta-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

/* The name of the computer is short; the folder gives way. */
.meta-item + .meta-item {
  flex: none;
  max-width: 45%;
}

.meta-item code {
  font-size: 12px;
}

.foot {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 38px;
  margin-top: auto;
}

.how {
  flex: 1;
  min-width: 0;
}
</style>
