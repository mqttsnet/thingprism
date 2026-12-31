<script setup lang="ts">
import { ref } from 'vue'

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

/** Card grid for proxies: exit location, IP purity, latency history, assigned accounts and quick checks. */
defineProps<{
  proxies: readonly Proxy[]
  now: Date
  current: string | null
  defaultProxyId?: string | null
  checking: boolean
  editable: boolean
}>()
const selected = defineModel<ReadonlySet<string>>('selected', { required: true })
const emit = defineEmits<{ open: [id: string]; assign: [proxy: Proxy] }>()

const { vendorIcon } = useVendors()
const actions = useProxyActions()
const SHOWN = 5
const SOON_DAYS = 7

const checkingIds = ref<ReadonlySet<string>>(new Set())

function toggle(id: string) {
  const next = new Set(selected.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selected.value = next
}

async function checkOne(proxy: Proxy) {
  if (checkingIds.value.has(proxy.id)) return
  const next = new Set(checkingIds.value)
  next.add(proxy.id)
  checkingIds.value = next
  await actions.check(proxy)
  const after = new Set(checkingIds.value)
  after.delete(proxy.id)
  checkingIds.value = after
}
</script>

<template>
  <ul class="cards">
    <li
      v-for="proxy in proxies"
      :key="proxy.id"
      data-testid="proxy-item"
      class="card"
      :class="{ active: proxy.id === current, warn: proxy.state === 'down' || proxy.state === 'changed' }"
      @click="emit('open', proxy.id)"
    >
      <div class="head">
        <label v-if="editable" class="pick" @click.stop>
          <input
            type="checkbox"
            class="tp-checkbox"
            :checked="selected.has(proxy.id)"
            :aria-label="t('proxies.select', { name: proxy.name })"
            @change="toggle(proxy.id)"
          />
        </label>
        <StatusDot :tone="PROXY_TONES[proxy.state]" />
        <div class="title-block">
          <span class="name-row">
            <b class="tp-strong tp-ellipsis">{{ proxy.name }}</b>
            <span v-if="proxy.id === defaultProxyId" class="tp-tag">{{ t('proxies.defaultTag') }}</span>
          </span>
          <span class="tp-sub tp-ellipsis addr">{{ addressText(proxy) }}</span>
        </div>
      </div>

      <div class="metrics">
        <div class="metric">
          <span class="tp-sub label">{{ t('proxies.column.exit') }}</span>
          <ExitCell :proxy="proxy" />
        </div>
        <div class="metric">
          <span class="tp-sub label">{{ t('proxies.column.quality') }}</span>
          <QualityCell :proxy="proxy" />
        </div>
      </div>

      <div class="latency-row">
        <span class="latency-val">
          <span v-if="checking || checkingIds.has(proxy.id) || proxy.state === 'unknown'" class="tp-sub">{{ t('proxies.checking') }}</span>
          <span v-else-if="proxy.state === 'down'" class="tp-warn">{{ t('proxies.state.down') }}</span>
          <span v-else class="tp-number">{{ proxy.latency_ms === null ? '—' : t('time.milliseconds', { value: proxy.latency_ms }) }}</span>
        </span>
        <HistoryBars :values="proxy.history" />
        <span class="tp-spacer" />
        <span
          v-if="proxy.expires_on"
          class="tp-sub expiry"
          :class="{ 'tp-warn': (daysLeft(proxy.expires_on, now) ?? Infinity) <= SOON_DAYS }"
        >
          {{ expiryText(daysLeft(proxy.expires_on, now)!) }}
        </span>
      </div>

      <div class="foot" @click.stop>
        <span class="users">
          <Tile
            v-for="a in actions.usersOf(proxy).slice(0, SHOWN)"
            :key="a.id"
            :icon="vendorIcon(a.vendor_id)"
            size="s"
            role="img"
            :aria-label="a.name"
            :title="a.name"
          />
          <span v-if="proxy.accounts > SHOWN" class="tp-sub">+{{ proxy.accounts - SHOWN }}</span>
          <span v-else-if="proxy.accounts === 0" class="tp-sub">{{ t('proxies.idle') }}</span>
        </span>
        <div v-if="editable" class="actions">
          <UiButton v-if="proxy.state === 'changed'" size="s" @click="actions.acceptExit(proxy)">{{ t('proxies.accept') }}</UiButton>
          <IconButton v-else icon="radar" :label="t('proxies.checkOne')" :loading="checkingIds.has(proxy.id)" @click="checkOne(proxy)" />
          <IconButton icon="users" :label="t('proxies.assign')" @click="emit('assign', proxy)" />
        </div>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(296px, 100%), 1fr));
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
  contain-intrinsic-size: auto 206px;
}

.card:hover {
  border-color: var(--tp-text-faint);
}

.card.active {
  border-color: var(--tp-secondary);
  box-shadow: var(--tp-raised-shadow);
}

.card.warn {
  border-color: color-mix(in srgb, var(--tp-warning) 45%, var(--tp-border));
}

.head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.pick {
  display: inline-flex;
  flex: none;
  cursor: pointer;
}

.title-block {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.addr {
  font-size: 12px;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.metric {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.label {
  font-size: 11.5px;
}

.latency-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.latency-val {
  font-size: 13px;
  font-weight: 550;
}

.expiry {
  font-size: 12px;
  white-space: nowrap;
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

.users {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.actions {
  display: flex;
  align-items: center;
  gap: 2px;
}
</style>
