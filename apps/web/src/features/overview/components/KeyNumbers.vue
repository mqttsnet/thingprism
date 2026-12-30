<script setup lang="ts">
import { computed } from 'vue'

import { usePreferences } from '@/app/preferences'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Icon from '@/shared/ui/Icon.vue'

import { ALL_DASHBOARD_METRICS, DEFAULT_OVERVIEW_METRICS, parseMetricList, type DashboardMetricId } from '../metrics'
import { curvePath, type comparison } from '../statistics'
import { SAMPLES } from '../useMinute'

/** Refined Flexy-inspired elevated KPI cards at the top of Overview, customizable by the user. */
const props = defineProps<{
  tokens: number
  requests: number
  compared: ReturnType<typeof comparison>
  minute: number
  samples: readonly number[]
  usable: number
  accounts: number
  cooling: number
  poolRemaining: number | null
  poolCount: number
  proxiesOk: number
  proxiesTotal: number
  proxiesBad: number
}>()

const preferences = usePreferences()
const workspaceId = useWorkspaceId()
const page = (name: string) => ({ name, params: { workspaceId: workspaceId.value } })
const curve = computed(() => curvePath(props.samples, 76, 24, SAMPLES))
const against = computed(() => props.compared && t(`overview.compared.${props.compared.kind}`, { value: props.compared.value }))

interface MetricCard {
  id: DashboardMetricId
  icon: string
  tone: 'success' | 'primary' | 'info' | 'secondary' | 'warning'
  to: ReturnType<typeof page>
  label: string
  value: string
  suffix?: string
  pill?: string
  pillTone?: 'ok' | 'warn' | 'muted'
  spark?: boolean
}

const byId = computed<Record<DashboardMetricId, MetricCard>>(() => {
  const meta = (id: DashboardMetricId) => ALL_DASHBOARD_METRICS.find((m) => m.id === id)!
  return {
    usable: {
      id: 'usable',
      icon: meta('usable').icon,
      tone: props.cooling > 0 || props.usable < props.accounts ? 'warning' : 'success',
      to: page('accounts'),
      label: t('overview.metrics.usable'),
      value: String(props.usable),
      suffix: `/ ${props.accounts}`,
      pill: props.cooling > 0 ? t('overview.metrics.cooling', { count: props.cooling }) : props.usable === props.accounts ? t('overview.metrics.allGood') : undefined,
      pillTone: props.cooling > 0 ? 'warn' : 'ok',
    },
    pools: {
      id: 'pools',
      icon: meta('pools').icon,
      tone: 'primary',
      to: page('pools'),
      label: t('overview.metrics.pools'),
      value: props.poolRemaining !== null ? `${props.poolRemaining}%` : String(props.poolCount),
      pill: props.poolCount > 0 ? t('overview.metrics.poolCount', { count: props.poolCount }) : t('overview.metrics.noPools'),
      pillTone: props.poolCount > 0 ? 'muted' : 'muted',
    },
    tokens: {
      id: 'tokens',
      icon: meta('tokens').icon,
      tone: 'info',
      to: page('usage'),
      label: t('overview.metrics.tokens'),
      value: formatTokens(props.tokens, true),
      pill: against.value || undefined,
      pillTone: 'muted',
    },
    minute: {
      id: 'minute',
      icon: meta('minute').icon,
      tone: 'secondary',
      to: page('usage'),
      label: t('overview.metrics.minute'),
      value: formatTokens(props.minute, true),
      spark: true,
    },
    proxies: {
      id: 'proxies',
      icon: meta('proxies').icon,
      tone: props.proxiesBad > 0 ? 'warning' : 'success',
      to: page('proxies'),
      label: t('overview.metrics.proxies'),
      value: props.proxiesTotal > 0 ? String(props.proxiesOk) : t('overview.metrics.direct'),
      suffix: props.proxiesTotal > 0 ? `/ ${props.proxiesTotal}` : undefined,
      pill: props.proxiesBad > 0 ? t('overview.metrics.proxyBad', { count: props.proxiesBad }) : props.proxiesTotal > 0 ? t('overview.metrics.allGood') : undefined,
      pillTone: props.proxiesBad > 0 ? 'warn' : 'ok',
    },
    requests: {
      id: 'requests',
      icon: meta('requests').icon,
      tone: 'primary',
      to: page('usage'),
      label: t('overview.metrics.requests'),
      value: props.requests.toLocaleString(),
      pill: t('overview.metrics.todayCount'),
      pillTone: 'muted',
    },
  }
})

const cards = computed(() =>
  parseMetricList(preferences.overviewMetrics, DEFAULT_OVERVIEW_METRICS).map((id) => byId.value[id]),
)
</script>

<template>
  <div class="numbers">
    <RouterLink v-for="card in cards" :key="card.id" :to="card.to" class="kpi">
      <div class="kpi-top">
        <span class="icon-badge" :class="`tone-${card.tone}`">
          <Icon :name="card.icon" :size="17" />
        </span>
        <span v-if="card.pill" class="pill tp-ellipsis" :class="`pill-${card.pillTone ?? 'muted'}`">
          {{ card.pill }}
        </span>
      </div>
      <b class="kpi-val">
        <span class="num">{{ card.value }}</span>
        <small v-if="card.suffix">{{ card.suffix }}</small>
        <svg v-if="card.spark" viewBox="0 0 76 24" aria-hidden="true"><path :d="curve" /></svg>
      </b>
      <span class="tp-sub kpi-label">{{ card.label }}</span>
    </RouterLink>
  </div>
</template>

<style scoped>
.numbers {
  display: grid;
  flex: none;
  grid-template-columns: repeat(auto-fit, minmax(min(204px, 100%), 1fr));
  gap: 12px;
  margin-top: 8px;
}

.kpi {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  padding: 14px 16px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
  box-shadow: var(--tp-raised-shadow);
  color: inherit;
  text-decoration: none;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    border-color 0.16s,
    box-shadow 0.16s;
}

.kpi:hover {
  transform: translateY(-2px);
  border-color: var(--tp-text-faint);
}

.kpi-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.icon-badge {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: var(--tp-radius-m);
}

.tone-success {
  background: color-mix(in srgb, var(--tp-success) 14%, transparent);
  color: var(--tp-success);
}

.tone-primary {
  background: color-mix(in srgb, var(--tp-primary) 16%, transparent);
  color: var(--tp-primary);
}

.tone-info {
  background: color-mix(in srgb, var(--tp-info) 14%, transparent);
  color: var(--tp-info);
}

.tone-secondary {
  background: color-mix(in srgb, var(--tp-secondary) 14%, transparent);
  color: var(--tp-secondary);
}

.tone-warning {
  background: color-mix(in srgb, var(--tp-warning) 16%, transparent);
  color: var(--tp-warning);
}

.pill {
  max-width: 68%;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 550;
}

.pill-ok {
  background: color-mix(in srgb, var(--tp-success) 12%, transparent);
  color: var(--tp-success);
}

.pill-warn {
  background: color-mix(in srgb, var(--tp-warning) 15%, transparent);
  color: var(--tp-warning);
}

.pill-muted {
  background: var(--tp-soft);
  color: var(--tp-text-muted);
}

.kpi-val {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: 25px;
  font-weight: 660;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.024em;
  line-height: 1.15;
}

.num {
  min-width: 0;
}

small {
  margin-left: -4px;
  color: var(--tp-text-muted);
  font-size: 14px;
  font-weight: 500;
  letter-spacing: 0;
}

.kpi-label {
  font-size: 12.5px;
}

svg {
  align-self: center;
  width: 72px;
  height: 22px;
  margin-left: auto;
  overflow: visible;
}

path {
  fill: none;
  stroke: var(--tp-secondary);
  stroke-width: 1.75;
  stroke-linecap: round;
  stroke-linejoin: round;
}
</style>
