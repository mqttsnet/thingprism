<script setup lang="ts">
import { usePools } from '@/features/pools/api'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'
import Tile from '@/shared/ui/Tile.vue'

import type { GatewayApp } from '../api'
import { useGatewayActions } from '../useGatewayActions'

/** Applications with a key of their own: what each may use, how much it did, and the way to stop it. */
defineProps<{ apps: readonly GatewayApp[]; now: Date; editable: boolean }>()
const emit = defineEmits<{ open: [app: GatewayApp] }>()
const pools = usePools()
const actions = useGatewayActions()

const HIGH = 85
const used = (app: GatewayApp) => (app.monthly_token_limit ? Math.min(100, (app.used_tokens / app.monthly_token_limit) * 100) : 0)
const may = (app: GatewayApp) => [t(app.models ? 'gateway.someModels' : 'gateway.allModels'), app.mcp && 'MCP'].filter(Boolean).join(' · ')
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
      <tr v-for="app in apps" :key="app.id" :class="{ 'is-link': editable }" @click="editable && emit('open', app)">
        <td>
          <span class="who">
            <Tile :icon="app.icon" />
            <span class="words">
              <b class="tp-strong tp-ellipsis">{{ app.name }}</b>
              <span class="tp-sub">{{ app.key_hint }}</span>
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
          <Meter v-if="app.monthly_token_limit" :value="used(app)" :label="t('gateway.column.month')" :height="5" :color="used(app) > HIGH ? 'var(--tp-warning-fill)' : undefined" />
        </td>
        <td class="col-low tp-sub cell-nowrap">{{ app.last_used_at ? sinceText(app.last_used_at, now) : t('gateway.neverUsed') }}</td>
        <td class="cell-actions">
          <div v-if="editable" @click.stop>
            <IconButton icon="sliders" :label="t('gateway.appSettings')" @click="emit('open', app)" />
            <IconButton icon="trash" :label="t('gateway.disconnect')" @click="actions.disconnect(app)" />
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
</style>
