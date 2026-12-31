<script setup lang="ts">
import { usePools } from '@/features/pools/api'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { GatewayApp } from '../api'
import { useGatewayActions } from '../useGatewayActions'

/** Card grid for connected gateway apps: key status, scope/pool, usage meter, guardrails and quick pause. */
defineProps<{ apps: readonly GatewayApp[]; now: Date; editable: boolean }>()
const emit = defineEmits<{ open: [app: GatewayApp] }>()
const pools = usePools()
const actions = useGatewayActions()

const HIGH = 85
const used = (app: GatewayApp) => (app.monthly_token_limit ? Math.min(100, (app.used_tokens / app.monthly_token_limit) * 100) : 0)
</script>

<template>
  <ul class="cards">
    <li
      v-for="app in apps"
      :key="app.id"
      data-testid="gateway-app"
      class="card"
      :class="{ clickable: editable, paused: !app.enabled || app.expired }"
      @click="editable && emit('open', app)"
    >
      <div class="head">
        <Tile :icon="app.icon" />
        <div class="title-block">
          <b class="tp-strong tp-ellipsis">{{ app.name }}</b>
          <span class="tp-sub tp-ellipsis sub">
            {{ app.key_hint }}
            <template v-if="app.expired"> · <span class="tp-warn">{{ t('gateway.appExpired') }}</span></template>
            <template v-else-if="!app.enabled"> · {{ t('gateway.appPaused') }}</template>
            <template v-else-if="app.expires_at"> · {{ t('gateway.expiresOn', { date: app.expires_at.slice(0, 10) }) }}</template>
          </span>
        </div>
        <div v-if="editable" @click.stop>
          <UiSwitch
            :model-value="app.enabled ?? true"
            :label="t('gateway.appEnabled', { name: app.name })"
            @update:model-value="(enabled) => actions.changeApp(app, { enabled })"
          />
        </div>
      </div>

      <div class="chips">
        <span class="chip">{{ t(app.models ? 'gateway.someModels' : 'gateway.allModels') }}</span>
        <span v-if="app.mcp" class="chip">MCP</span>
        <span v-if="app.rpm_limit" class="chip tp-number">{{ t('gateway.rpmBadge', { limit: app.rpm_limit }) }}</span>
        <span v-if="app.pool_gone" class="chip chip-warn">{{ t('gateway.poolGone') }}</span>
        <span v-else class="chip">{{ app.pool_id ? (pools.byId.value.get(app.pool_id)?.name ?? '…') : t('gateway.everyKey') }}</span>
      </div>

      <div class="usage-box">
        <div class="usage-row">
          <span class="tp-sub">{{ t('gateway.column.month') }}</span>
          <span class="tp-number usage-val">
            {{ formatTokens(app.used_tokens) }} / {{ app.monthly_token_limit ? formatTokens(app.monthly_token_limit) : t('gateway.noLimit') }}
          </span>
        </div>
        <Meter
          v-if="app.monthly_token_limit"
          :value="used(app)"
          :label="t('gateway.column.month')"
          :height="5"
          :color="used(app) > HIGH ? 'var(--tp-warning-fill)' : undefined"
        />
        <div v-if="app.daily_token_limit" class="tp-sub tp-number daily">
          {{ t('gateway.todayUsed', { used: formatTokens(app.used_tokens_today ?? 0), limit: formatTokens(app.daily_token_limit) }) }}
        </div>
      </div>

      <div class="foot" @click.stop>
        <span class="tp-sub last-used">{{ app.last_used_at ? sinceText(app.last_used_at, now) : t('gateway.neverUsed') }}</span>
        <div v-if="editable" class="actions">
          <UiButton size="s" icon="sliders" @click="emit('open', app)">{{ t('gateway.appSettings') }}</UiButton>
          <IconButton icon="trash" :label="t('gateway.disconnect')" @click="actions.disconnect(app)" />
        </div>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr));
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
  transition: border-color 0.16s;
  content-visibility: auto;
  contain-intrinsic-size: auto 210px;
}

.card.clickable {
  cursor: pointer;
}

.card.clickable:hover {
  border-color: var(--tp-text-faint);
}

.card.paused {
  background: color-mix(in srgb, var(--tp-surface) 92%, var(--tp-soft));
}

.head {
  display: flex;
  align-items: center;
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

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  font-size: 12px;
}

.chip-warn {
  background: color-mix(in srgb, var(--tp-warning) 14%, transparent);
  color: var(--tp-warning);
}

.usage-box {
  display: grid;
  gap: 6px;
  padding: 9px 11px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.usage-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
}

.usage-val {
  font-weight: 550;
}

.daily {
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

.last-used {
  font-size: 12px;
}

.actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
</style>
