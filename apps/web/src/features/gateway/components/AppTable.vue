<script setup lang="ts">
import { usePools } from '@/features/pools/api'
import { labelText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'
import { RowOf } from '@/shared/ui/row'
import Tile from '@/shared/ui/Tile.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { GatewayApp } from '../api'
import { useGatewayActions } from '../useGatewayActions'

/** Applications with a key of their own: what each may use, how much it did, guardrails and instant pause. */
defineProps<{ apps: readonly GatewayApp[]; now: Date; editable: boolean }>()
const emit = defineEmits<{ open: [app: GatewayApp] }>()
const pools = usePools()
const actions = useGatewayActions()

const HIGH = 85
const used = (app: GatewayApp) => (app.monthly_token_limit ? Math.min(100, (app.used_tokens / app.monthly_token_limit) * 100) : 0)
const may = (app: GatewayApp) =>
  [
    t(app.models ? 'gateway.someModels' : 'gateway.allModels'),
    app.mcp && 'MCP',
    app.rpm_limit ? t('gateway.rpmBadge', { limit: app.rpm_limit }) : null,
  ]
    .filter(Boolean)
    .join(' · ')
</script>

<template>
  <table class="tp-table">
    <thead>
      <tr>
        <th>{{ t('gateway.column.app') }}</th>
        <th class="col-mid">{{ t('gateway.column.may') }}</th>
        <th>{{ t('gateway.column.month') }}</th>
        <th class="col-low">{{ t('gateway.column.lastUsed') }}</th>
        <th><span class="tp-visually-hidden">{{ t('common.more') }}</span></th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="app in apps"
        :key="app.id" data-testid="gateway-app"
        :class="{ 'is-link': editable, paused: !app.enabled || app.expired }"
        @click="editable && emit('open', app)"
      >
        <td>
          <span class="who">
            <Tile :icon="app.icon" />
            <span class="words">
              <b class="tp-strong tp-ellipsis">{{ labelText(app.name) }}</b>
              <span class="tp-sub">
                {{ app.key_hint }}
                <template v-if="app.expired"> · <span class="tp-warn">{{ t('gateway.appExpired') }}</span></template>
                <template v-else-if="!app.enabled"> · {{ t('gateway.appPaused') }}</template>
                <template v-else-if="app.expires_at"> · {{ t('gateway.expiresOn', { date: app.expires_at.slice(0, 10) }) }}</template>
              </span>
            </span>
          </span>
        </td>
        <td class="col-mid tp-sub">
          {{ may(app) }}
          <!-- Without its pool it gets nothing; that is not the same as every key. -->
          <div v-if="app.pool_gone" class="tp-warn">{{ t('gateway.poolGone') }}</div>
          <div v-else>{{ app.pool_id ? (pools.byId.value.get(app.pool_id)?.name ?? '…') : t('gateway.everyKey') }}</div>
        </td>
        <td class="month">
          <span class="tp-sub tp-number">
            {{ formatTokens(app.used_tokens) }} / {{ app.monthly_token_limit ? formatTokens(app.monthly_token_limit) : t('gateway.noLimit') }}
          </span>
          <div v-if="app.daily_token_limit" class="tp-sub tp-number daily">
            {{ t('gateway.todayUsed', { used: formatTokens(app.used_tokens_today ?? 0), limit: formatTokens(app.daily_token_limit) }) }}
          </div>
          <Meter v-if="app.monthly_token_limit" :value="used(app)" :label="t('gateway.column.month')" :height="5" :color="used(app) > HIGH ? 'var(--tp-warning-fill)' : undefined" />
        </td>
        <td class="col-low tp-sub cell-nowrap">{{ app.last_used_at ? sinceText(app.last_used_at, now) : t('gateway.neverUsed') }}</td>
        <td class="cell-actions">
          <div v-if="editable" @click.stop>
            <RowOf :name="labelText(app.name)">
              <UiSwitch
                :model-value="app.enabled ?? true"
                :label="t('gateway.appEnabled', { name: labelText(app.name) })"
                @update:model-value="(enabled) => actions.changeApp(app, { enabled })"
              />
              <IconButton icon="sliders" :label="t('gateway.appSettings')" @click="emit('open', app)" />
              <IconButton icon="trash" :label="t('gateway.disconnect')" @click="actions.disconnect(app)" />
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
}

.words {
  display: grid;
  min-width: 0;
}

.month {
  width: 210px;
}

.daily {
  font-size: 0.78rem;
}

.paused td:first-child {
  opacity: 0.72;
}
</style>
