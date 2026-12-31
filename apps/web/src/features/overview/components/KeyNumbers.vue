<script setup lang="ts">
import { computed } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { usePreferences } from '@/app/preferences'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'

import { DEFAULT_OVERVIEW_METRICS, parseMetricList, type DashboardMetricId } from '../metrics'
import { curvePath, type comparison } from '../statistics'
import { SAMPLES } from '../useMinute'

/**
 * The typographic KPI strip at the top of Overview, matching the ThingPrism prototype's clean editorial
 * rhythm (large hero numeral, live cyan sparkline, tabular ratios) while remaining user-customizable.
 */
const props = defineProps<{
  tokens: number
  requests: number
  compared: ReturnType<typeof comparison>
  minute: number
  samples: readonly number[]
  usable: number
  accounts: number
  attention: number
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

const usableNote = computed(() => {
  if (props.attention) return t('overview.alertAccounts', { count: props.attention })
  return props.cooling ? t('overview.metrics.cooling', { count: props.cooling }) : undefined
})

interface MetricCell {
  id: DashboardMetricId
  to?: RouteLocationRaw
  value: string
  suffix?: string
  label: string
  note?: string
  warn?: boolean
  spark?: boolean
}

const byId = computed<Record<DashboardMetricId, MetricCell>>(() => ({
  tokens: {
    id: 'tokens',
    to: page('usage'),
    value: formatTokens(props.tokens, true),
    label: t('overview.tokensToday'),
    note: against.value || undefined,
  },
  minute: {
    id: 'minute',
    value: formatTokens(props.minute, true),
    label: t('overview.lastMinute'),
    spark: true,
  },
  requests: {
    id: 'requests',
    to: page('usage'),
    value: props.requests.toLocaleString(),
    label: t('overview.requestsToday'),
  },
  usable: {
    id: 'usable',
    // Whoever presses it wants to see those that need something.
    to: { ...page('accounts'), query: props.attention ? { show: 'attention' } : undefined },
    value: String(props.usable),
    suffix: `/ ${props.accounts}`,
    label: t('overview.usable'),
    note: usableNote.value,
    warn: true,
  },
  pools: {
    id: 'pools',
    to: page('pools'),
    value: props.poolRemaining !== null ? `${props.poolRemaining}%` : String(props.poolCount),
    label: t('overview.metrics.pools'),
    note: props.poolCount > 0 ? t('overview.metrics.poolCount', { count: props.poolCount }) : t('overview.metrics.noPools'),
  },
  proxies: {
    id: 'proxies',
    to: page('proxies'),
    value: props.proxiesTotal > 0 ? String(props.proxiesOk) : t('overview.metrics.direct'),
    suffix: props.proxiesTotal > 0 ? `/ ${props.proxiesTotal}` : undefined,
    label: t('overview.metrics.proxies'),
    note: props.proxiesBad > 0 ? t('overview.metrics.proxyBad', { count: props.proxiesBad }) : undefined,
    warn: props.proxiesBad > 0,
  },
}))

const cells = computed(() =>
  parseMetricList(preferences.overviewMetrics, DEFAULT_OVERVIEW_METRICS).map((id) => byId.value[id]),
)
const gridClass = computed(() => (cells.value.length === 4 ? 'quad' : 'auto'))
</script>

<template>
  <div class="numbers" :class="gridClass">
    <component
      :is="cell.to ? 'RouterLink' : 'div'"
      v-for="(cell, index) in cells"
      :key="cell.id"
      :to="cell.to"
      class="cell"
      :class="{ hero: index === 0 }"
    >
      <b class="tp-number">
        <span>{{ cell.value }}</span>
        <small v-if="cell.suffix">{{ cell.suffix }}</small>
        <svg v-if="cell.spark" viewBox="0 0 76 24" aria-hidden="true"><path :d="curve" /></svg>
      </b>
      <span class="tp-sub caption tp-ellipsis" :title="[cell.label, cell.note].filter(Boolean).join(' · ')">
        <span>{{ cell.label }}</span>
        <template v-if="cell.note">
          <span> · </span>
          <span :class="{ 'tp-warn': cell.warn }">{{ cell.note }}</span>
        </template>
      </span>
    </component>
  </div>
</template>

<style scoped>
.numbers {
  display: grid;
  flex: none;
  gap: 12px 28px;
  margin-top: 8px;
}

.quad {
  grid-template-columns: 1.35fr 1.25fr 1fr 1fr;
}

.auto {
  grid-template-columns: repeat(auto-fit, minmax(min(176px, 100%), 1fr));
}

.cell {
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  gap: 2px;
  min-width: 0;
  color: inherit;
  text-decoration: none;
}

b {
  display: flex;
  align-items: baseline;
  gap: 12px;
  font-size: 24px;
  font-weight: 620;
  letter-spacing: -0.022em;
  line-height: 1.25;
}

.hero b {
  font-size: 32px;
  line-height: 0.98;
}

small {
  margin-left: -8px;
  color: var(--tp-text-muted);
  font-size: 15px;
  font-weight: 500;
  letter-spacing: 0;
}

a.cell:hover .caption {
  color: var(--tp-text);
}

.caption {
  transition: color 0.16s;
}

svg {
  align-self: center;
  width: 76px;
  height: 24px;
  overflow: visible;
}

path {
  fill: none;
  stroke: var(--tp-secondary);
  stroke-width: 1.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}

@container page (max-width: 43rem) {
  .quad {
    grid-template-columns: 1fr 1fr;
  }
}

@media (max-width: 760px) {
  .quad {
    grid-template-columns: 1fr 1fr;
  }

  .cell {
    justify-content: flex-start;
  }

  .caption {
    white-space: normal;
  }
}
</style>
