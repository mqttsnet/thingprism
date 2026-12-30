<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { usable } from '@/features/accounts/state'
import { useAccountContext } from '@/features/accounts/useAccountContext'
import { usePools } from '@/features/pools/api'
import { isProblem } from '@/features/proxies/state'
import { useUsage, type Days } from '@/features/usage/api'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'

import {
  ALL_DASHBOARD_METRICS,
  DEFAULT_FLOATING_METRICS,
  FLOATING_DASHBOARD_METRICS,
  MAX_FLOATING_METRICS,
  parseMetricList,
  type DashboardMetricId,
} from '../metrics'
import DashboardCustomizeSheet from './DashboardCustomizeSheet.vue'

/**
 * Refined frosted-glass floating HUD showing 1–4 customizable live key indicators across workspace pages.
 * Collapses to a minimal status orb in one click and hides automatically on chat/terminal/mobile screens.
 */
const props = defineProps<{ workspaceId: string }>()
const route = useRoute()
const preferences = usePreferences()
const { has } = useWorkspace()

const accounts = useAccounts()
const pools = usePools()
const usage = useUsage(ref<Days>(1))
const { context, now: clock, proxies } = useAccountContext()

const customizing = ref(false)

const hiddenRoute = computed(() => route.name === 'chat' || route.name === 'terminal')
const activeAccounts = computed(() => (accounts.data.value ?? []).filter((a) => a.status !== 'paused'))
const visible = computed(
  () =>
    preferences.floatingMetricsEnabled &&
    has('accounts') &&
    !hiddenRoute.value &&
    activeAccounts.value.length > 0,
)

const usableCount = computed(() => activeAccounts.value.filter((a) => usable(a, context.value)).length)
const coolingCount = computed(() => {
  const nowMs = clock.value.getTime()
  return activeAccounts.value.filter(
    (a) => (a.cooldown_until && new Date(a.cooldown_until).getTime() > nowMs) || (a.resting_models?.length ?? 0) > 0,
  ).length
})
const poolList = computed(() => pools.data.value ?? [])
const avgPoolRemaining = computed<number | null>(() => {
  const scored = poolList.value.map((p) => p.remaining).filter((n): n is number => n !== null)
  if (!scored.length) return null
  return Math.round(scored.reduce((sum, n) => sum + n, 0) / scored.length)
})
const proxyList = computed(() => proxies.data.value ?? [])
const proxyBad = computed(() => proxyList.value.filter(isProblem).length)
const proxyOk = computed(() => proxyList.value.length - proxyBad.value)
const todayTokens = computed(() => usage.data.value?.total.total ?? 0)
const todayRequests = computed(() => usage.data.value?.requests ?? 0)
const hasAlert = computed(() => proxyBad.value > 0 || coolingCount.value > 0 || usableCount.value < activeAccounts.value.length)

const page = (name: string) => ({ name, params: { workspaceId: props.workspaceId } })

interface FloatingPill {
  id: DashboardMetricId
  icon: string
  tone: 'success' | 'primary' | 'info' | 'secondary' | 'warning'
  to: ReturnType<typeof page>
  label: string
  value: string
}

const byId = computed<Record<DashboardMetricId, FloatingPill>>(() => {
  const meta = (id: DashboardMetricId) => ALL_DASHBOARD_METRICS.find((m) => m.id === id)!
  return {
    usable: {
      id: 'usable',
      icon: meta('usable').icon,
      tone: coolingCount.value > 0 || usableCount.value < activeAccounts.value.length ? 'warning' : 'success',
      to: page('accounts'),
      label: t('overview.metrics.usable'),
      value: `${usableCount.value}/${activeAccounts.value.length}`,
    },
    pools: {
      id: 'pools',
      icon: meta('pools').icon,
      tone: 'primary',
      to: page('pools'),
      label: t('overview.metrics.pools'),
      value: avgPoolRemaining.value !== null ? `${avgPoolRemaining.value}%` : String(poolList.value.length),
    },
    tokens: {
      id: 'tokens',
      icon: meta('tokens').icon,
      tone: 'info',
      to: page('usage'),
      label: t('overview.metrics.tokens'),
      value: formatTokens(todayTokens.value, true),
    },
    minute: {
      id: 'minute',
      icon: meta('minute').icon,
      tone: 'secondary',
      to: page('overview'),
      label: t('overview.metrics.minute'),
      value: formatTokens(todayTokens.value, true),
    },
    proxies: {
      id: 'proxies',
      icon: meta('proxies').icon,
      tone: proxyBad.value > 0 ? 'warning' : 'success',
      to: page('proxies'),
      label: t('overview.metrics.proxies'),
      value: proxyList.value.length > 0 ? `${proxyOk.value}/${proxyList.value.length}` : t('overview.metrics.direct'),
    },
    requests: {
      id: 'requests',
      icon: meta('requests').icon,
      tone: 'primary',
      to: page('usage'),
      label: t('overview.metrics.requests'),
      value: todayRequests.value.toLocaleString(),
    },
  }
})

const floatingAllowed = new Set<string>(FLOATING_DASHBOARD_METRICS.map((m) => m.id))
const items = computed(() =>
  parseMetricList(preferences.floatingMetrics, DEFAULT_FLOATING_METRICS, MAX_FLOATING_METRICS, floatingAllowed).map(
    (id) => byId.value[id],
  ),
)
</script>

<template>
  <aside v-if="visible" class="dock" :aria-label="t('overview.floating.label')">
    <button
      v-if="preferences.floatingMetricsCollapsed"
      type="button"
      class="orb"
      :title="t('overview.floating.expand')"
      :aria-label="t('overview.floating.expand')"
      @click="preferences.floatingMetricsCollapsed = false"
    >
      <StatusDot :tone="hasAlert ? 'warn' : 'ok'" />
      <span class="orb-val tp-number">{{ usableCount }}/{{ activeAccounts.length }}</span>
    </button>

    <div v-else class="pill">
      <RouterLink
        v-for="item in items"
        :key="item.id"
        :to="item.to"
        class="seg"
        :title="`${item.label} · ${item.value}`"
      >
        <span class="seg-icon" :class="`tone-${item.tone}`">
          <Icon :name="item.icon" :size="13" />
        </span>
        <span class="seg-copy">
          <b class="tp-number">{{ item.value }}</b>
          <span class="seg-label">{{ item.label }}</span>
        </span>
      </RouterLink>
      <span class="divider" aria-hidden="true" />
      <div class="tools">
        <IconButton icon="sliders" :size="14" :label="t('overview.floating.customize')" @click="customizing = true" />
        <IconButton icon="dockdown" :size="14" :label="t('overview.floating.collapse')" @click="preferences.floatingMetricsCollapsed = true" />
      </div>
    </div>
  </aside>

  <DashboardCustomizeSheet v-model:open="customizing" />
</template>

<style scoped>
.dock {
  position: fixed;
  right: 24px;
  bottom: 48px;
  z-index: var(--tp-z-drawer);
  animation: tp-view-in 0.28s var(--tp-spring);
}

.orb {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 36px;
  padding: 0 13px;
  border: 1px solid var(--tp-border);
  border-radius: 999px;
  background: color-mix(in srgb, var(--tp-surface) 88%, transparent);
  backdrop-filter: blur(18px) saturate(1.2);
  box-shadow: var(--tp-pop-shadow);
  color: var(--tp-text);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    border-color 0.16s;
}

.orb:hover {
  transform: translateY(-2px);
  border-color: var(--tp-text-faint);
}

.pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 6px 5px 8px;
  border: 1px solid var(--tp-border);
  border-radius: 999px;
  background: color-mix(in srgb, var(--tp-surface) 86%, transparent);
  backdrop-filter: blur(18px) saturate(1.2);
  box-shadow: var(--tp-pop-shadow);
}

.seg {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 4px 10px 4px 6px;
  border-radius: 999px;
  color: inherit;
  text-decoration: none;
  transition: background-color 0.14s;
}

.seg:hover {
  background: var(--tp-soft);
}

.seg-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
}

.tone-success {
  background: color-mix(in srgb, var(--tp-success) 15%, transparent);
  color: var(--tp-success);
}

.tone-primary {
  background: color-mix(in srgb, var(--tp-primary) 17%, transparent);
  color: var(--tp-primary);
}

.tone-info {
  background: color-mix(in srgb, var(--tp-info) 15%, transparent);
  color: var(--tp-info);
}

.tone-secondary {
  background: color-mix(in srgb, var(--tp-secondary) 15%, transparent);
  color: var(--tp-secondary);
}

.tone-warning {
  background: color-mix(in srgb, var(--tp-warning) 16%, transparent);
  color: var(--tp-warning);
}

.seg-copy {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
}

.seg-copy b {
  font-size: 13px;
  font-weight: 640;
}

.seg-label {
  color: var(--tp-text-muted);
  font-size: 11.5px;
  white-space: nowrap;
}

.divider {
  width: 1px;
  height: 20px;
  margin: 0 2px;
  background: var(--tp-border);
}

.tools {
  display: inline-flex;
  align-items: center;
}

@media (max-width: 900px) {
  .seg-label {
    display: none;
  }
}

@media (max-width: 760px) {
  .dock {
    display: none;
  }
}
</style>
