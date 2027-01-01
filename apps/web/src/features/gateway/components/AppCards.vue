<script setup lang="ts">
import { usePools } from '@/features/pools/api'
import { labelText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Meter from '@/shared/ui/Meter.vue'
import { RowOf } from '@/shared/ui/row'
import Tile from '@/shared/ui/Tile.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import type { GatewayApp } from '../api'
import { useGatewayActions } from '../useGatewayActions'

/** The connected apps as cards: what each uses, how much of it this month, and whether it may. */
const props = defineProps<{ apps: readonly GatewayApp[]; now: Date; editable: boolean }>()
const emit = defineEmits<{ open: [app: GatewayApp] }>()
const pools = usePools()
const actions = useGatewayActions()

const HIGH = 85
/** Whose keys it uses, and only the limits it has. */
const limits = (app: GatewayApp) =>
  [
    app.pool_id ? (pools.byId.value.get(app.pool_id)?.name ?? '…') : t('gateway.everyKey'),
    app.models && t('gateway.someModels'),
    app.mcp && 'MCP',
    app.rpm_limit && t('gateway.rpmBadge', { limit: app.rpm_limit }),
    app.daily_token_limit && t('gateway.todayUsed', { used: formatTokens(app.used_tokens_today ?? 0), limit: formatTokens(app.daily_token_limit) }),
  ]
    .filter(Boolean)
    .join(' · ')
function noteOf(app: GatewayApp) {
  if (app.expired) return t('gateway.appExpired')
  if (!app.enabled) return t('gateway.appPaused')
  if (app.expires_at) return t('gateway.expiresOn', { date: app.expires_at.slice(0, 10) })
  return app.last_used_at ? sinceText(app.last_used_at, props.now) : t('gateway.neverUsed')
}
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
        <component :is="editable ? 'button' : 'div'" class="open title-block" @click.stop="editable && emit('open', app)">
          <b class="tp-strong tp-ellipsis">{{ labelText(app.name) }}</b>
          <span class="tp-sub tp-ellipsis">{{ app.key_hint }}</span>
        </component>
        <div v-if="editable" @click.stop>
          <UiSwitch
            :model-value="app.enabled ?? true"
            :label="t('gateway.appEnabled', { name: labelText(app.name) })"
            @update:model-value="(enabled) => actions.changeApp(app, { enabled })"
          />
        </div>
      </div>

      <div class="uses tp-sub">
        <Icon :name="app.pool_id ? 'pool' : 'key'" :size="14" />
        <span v-if="app.pool_gone" class="tp-warn">{{ t('gateway.poolGone') }}</span>
        <span v-else class="tp-ellipsis">{{ limits(app) }}</span>
      </div>

      <div class="foot">
        <div class="month">
          <span class="tp-number">
            <b>{{ formatTokens(app.used_tokens) }}</b>
            <span class="tp-sub">{{ app.monthly_token_limit ? t('gateway.ofMonth', { limit: formatTokens(app.monthly_token_limit) }) : t('gateway.thisMonth') }}</span>
          </span>
          <Meter
            v-if="app.monthly_token_limit"
            :value="used(app)"
            :label="t('gateway.column.month')"
            :height="4"
            :color="used(app) > HIGH ? 'var(--tp-warning-fill)' : undefined"
          />
        </div>
        <span v-if="noteOf(app)" class="tp-sub" :class="{ 'tp-warn': app.expired }">{{ noteOf(app) }}</span>
        <div v-if="editable" @click.stop>
          <RowOf :name="labelText(app.name)"><IconButton icon="trash" :label="t('gateway.disconnect')" @click="actions.disconnect(app)" /></RowOf>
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
  contain-intrinsic-size: auto 150px;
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

.head,
.foot {
  display: flex;
  align-items: center;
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

.uses {
  display: flex;
  align-items: center;
  gap: 6px;
}

.month {
  display: grid;
  flex: 1;
  gap: 5px;
  min-width: 0;
}

b {
  font-weight: 600;
}

.month .tp-sub {
  margin-left: 6px;
}
</style>
