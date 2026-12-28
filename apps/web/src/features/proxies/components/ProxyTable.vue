<script setup lang="ts">
import { useVendors } from '@/features/accounts/vendors'
import { t } from '@/shared/i18n/text'
import { daysLeft, expiryText } from '@/shared/lib/time'
import HistoryBars from '@/shared/ui/HistoryBars.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Proxy } from '../api'
import { PROXY_TONES } from '../state'
import { addressText } from '../texts'
import { useProxyActions } from '../useProxyActions'
import ExitCell from './ExitCell.vue'
import QualityCell from './QualityCell.vue'

/** Every proxy: where it comes out, how clean and quick it is, and who uses it. */
defineProps<{ proxies: readonly Proxy[]; now: Date; current: string | null; checking: boolean; editable: boolean }>()
const emit = defineEmits<{ open: [id: string]; assign: [proxy: Proxy] }>()
const { vendorIcon } = useVendors()
const actions = useProxyActions()

/** Icons of the accounts that use it, before it says how many more there are. */
const SHOWN = 4
const SOON_DAYS = 7
</script>

<template>
  <table class="tp-table">
    <thead>
      <tr>
        <th>{{ t('nav.proxies') }}</th>
        <th>{{ t('proxies.column.exit') }}</th>
        <th class="col-mid">{{ t('proxies.column.quality') }}</th>
        <th>{{ t('proxies.column.latency') }}</th>
        <th class="col-low">{{ t('proxies.column.users') }}</th>
        <th class="col-low">{{ t('proxies.column.expiry') }}</th>
        <th><span class="tp-visually-hidden">{{ t('common.more') }}</span></th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="proxy in proxies" :key="proxy.id" class="is-link" :class="{ 'is-current': proxy.id === current }" @click="emit('open', proxy.id)">
        <td>
          <button type="button" class="open" @click.stop="emit('open', proxy.id)">
            <StatusDot :tone="PROXY_TONES[proxy.state]" />
            <span class="words">
              <b class="tp-strong tp-ellipsis">{{ proxy.name }}</b>
              <span class="tp-sub tp-ellipsis">{{ addressText(proxy) }}</span>
            </span>
          </button>
        </td>
        <td><ExitCell :proxy="proxy" /></td>
        <td class="col-mid"><QualityCell :proxy="proxy" /></td>
        <td>
          <span class="latency">
            <span v-if="checking || proxy.state === 'unknown'" class="tp-sub">{{ t('proxies.checking') }}</span>
            <span v-else-if="proxy.state === 'down'" class="tp-warn">{{ t('proxies.state.down') }}</span>
            <span v-else class="tp-number">{{ proxy.latency_ms === null ? '—' : t('time.milliseconds', { value: proxy.latency_ms }) }}</span>
            <HistoryBars :values="proxy.history" />
          </span>
        </td>
        <td class="col-low">
          <span class="users">
            <Tile v-for="a in actions.usersOf(proxy).slice(0, SHOWN)" :key="a.id" :icon="vendorIcon(a.vendor_id)" size="s" role="img" :aria-label="a.name" :title="a.name" />
            <span v-if="proxy.accounts > SHOWN" class="tp-sub">+{{ proxy.accounts - SHOWN }}</span>
            <span v-else-if="proxy.accounts === 0" class="tp-sub">{{ t('proxies.idle') }}</span>
          </span>
        </td>
        <td class="col-low tp-sub cell-nowrap" :class="{ 'tp-warn': (daysLeft(proxy.expires_on, now) ?? Infinity) <= SOON_DAYS }">
          {{ proxy.expires_on ? expiryText(daysLeft(proxy.expires_on, now)!) : '—' }}
        </td>
        <td class="cell-actions">
          <div v-if="editable" @click.stop>
            <UiButton v-if="proxy.state === 'changed'" size="s" @click="actions.acceptExit(proxy)">{{ t('proxies.accept') }}</UiButton>
            <IconButton v-else icon="radar" :label="t('proxies.checkOne')" @click="actions.check(proxy)" />
            <IconButton icon="users" :label="t('proxies.assign')" @click="emit('assign', proxy)" />
          </div>
        </td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped>
.open {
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

.latency {
  display: grid;
  gap: 4px;
}

.users {
  display: flex;
  align-items: center;
  gap: 5px;
}
</style>
