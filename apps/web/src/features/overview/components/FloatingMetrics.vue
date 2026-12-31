<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { diagnoseAccounts } from '@/features/accounts/health'
import { usable } from '@/features/accounts/state'
import { useAccountActions } from '@/features/accounts/useAccountActions'
import { useAccountContext } from '@/features/accounts/useAccountContext'
import { usePools } from '@/features/pools/api'
import { isProblem } from '@/features/proxies/state'
import { useUsage, type Days } from '@/features/usage/api'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import Popover from '@/shared/ui/Popover.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import {
  ALL_DASHBOARD_METRICS,
  DEFAULT_FLOATING_METRICS,
  FLOATING_DASHBOARD_METRICS,
  MAX_FLOATING_METRICS,
  nearestCorner,
  parseMetricList,
  type DashboardMetricId,
} from '../metrics'
import DashboardCustomizeSheet from './DashboardCustomizeSheet.vue'

/**
 * Refined frosted-glass floating HUD showing 1–4 customizable live key indicators across workspace pages.
 * Draggable to any of the four screen corners, collapses to a minimal status orb, and offers a quick
 * issue preview popover whenever accounts or proxies need attention.
 */
const props = defineProps<{ workspaceId: string }>()
const route = useRoute()
const router = useRouter()
const preferences = usePreferences()
const { has, allowed } = useWorkspace()

const accounts = useAccounts()
const accountActions = useAccountActions()
const pools = usePools()
const usage = useUsage(ref<Days>(1))
const { context, now: clock, proxies } = useAccountContext()

const customizing = ref(false)
const alertsOpen = ref(false)
const wakingAll = ref(false)
const dockEl = ref<HTMLElement | null>(null)
const alertTrigger = ref<HTMLElement | null>(null)

const dragging = ref(false)
const dragOffset = ref({ x: 0, y: 0 })
let dragMoved = false

/** 总览 has the same figures at its top; a chat and a terminal need the whole page. */
const hiddenRoute = computed(() => ['overview', 'chat', 'terminal'].includes(String(route.name)))
const activeAccounts = computed(() => (accounts.data.value ?? []).filter((a) => a.status !== 'paused'))
const visible = computed(
  () =>
    preferences.floatingMetricsEnabled &&
    has('accounts') &&
    !hiddenRoute.value &&
    activeAccounts.value.length > 0,
)

const usableCount = computed(() => activeAccounts.value.filter((a) => usable(a, context.value)).length)
const coolingAccounts = computed(() => {
  const nowMs = clock.value.getTime()
  return activeAccounts.value.filter(
    (a) => (a.cooldown_until && new Date(a.cooldown_until).getTime() > nowMs) || (a.resting_models?.length ?? 0) > 0,
  )
})
const coolingCount = computed(() => coolingAccounts.value.length)
const poolList = computed(() => pools.data.value ?? [])
const avgPoolRemaining = computed<number | null>(() => {
  const scored = poolList.value.map((p) => p.remaining).filter((n): n is number => n !== null)
  if (!scored.length) return null
  return Math.round(scored.reduce((sum, n) => sum + n, 0) / scored.length)
})
const proxyList = computed(() => proxies.data.value ?? [])
const badProxies = computed(() => proxyList.value.filter(isProblem))
const proxyBad = computed(() => badProxies.value.length)
const proxyOk = computed(() => proxyList.value.length - proxyBad.value)
const todayTokens = computed(() => usage.data.value?.total.total ?? 0)
const todayRequests = computed(() => usage.data.value?.requests ?? 0)

const health = computed(() => diagnoseAccounts(activeAccounts.value, context.value))
const alertCount = computed(() => health.value.findings.length + proxyBad.value)
const hasAlert = computed(() => alertCount.value > 0 || usableCount.value < activeAccounts.value.length)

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

const dockStyle = computed(() =>
  dragging.value ? { transform: `translate3d(${dragOffset.value.x}px, ${dragOffset.value.y}px, 0)` } : undefined,
)

function startDrag(event: PointerEvent) {
  if (event.button !== 0) return
  const startX = event.clientX
  const startY = event.clientY
  dragMoved = false
  const target = event.currentTarget as HTMLElement | null
  target?.setPointerCapture?.(event.pointerId)

  const onMove = (e: PointerEvent) => {
    const dx = e.clientX - startX
    const dy = e.clientY - startY
    if (!dragMoved && Math.hypot(dx, dy) > 6) {
      dragMoved = true
      dragging.value = true
      alertsOpen.value = false
    }
    if (dragMoved) dragOffset.value = { x: dx, y: dy }
  }

  const onEnd = () => {
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onEnd)
    window.removeEventListener('pointercancel', onEnd)
    if (dragMoved && dockEl.value) {
      const rect = dockEl.value.getBoundingClientRect()
      preferences.floatingMetricsCorner = nearestCorner(
        rect.left + rect.width / 2,
        rect.top + rect.height / 2,
        window.innerWidth,
        window.innerHeight,
      )
    }
    dragging.value = false
    dragOffset.value = { x: 0, y: 0 }
  }

  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onEnd)
  window.addEventListener('pointercancel', onEnd)
}

function expandOrb() {
  if (dragMoved) {
    dragMoved = false
    return
  }
  preferences.floatingMetricsCollapsed = false
}

function jumpAccount(id: string) {
  alertsOpen.value = false
  void router.push({ name: 'accounts', params: { workspaceId: props.workspaceId }, query: { id } })
}

function jumpProxy(id: string) {
  alertsOpen.value = false
  void router.push({ name: 'proxies', params: { workspaceId: props.workspaceId }, query: { id } })
}

async function wakeAllCooling() {
  if (!coolingAccounts.value.length) return
  wakingAll.value = true
  await accountActions.wake(coolingAccounts.value)
  wakingAll.value = false
}
</script>

<template>
  <aside
    v-if="visible"
    ref="dockEl"
    class="dock"
    :class="[`corner-${preferences.floatingMetricsCorner}`, { dragging }]"
    :style="dockStyle"
    :aria-label="t('overview.floating.label')"
  >
    <button
      v-if="preferences.floatingMetricsCollapsed"
      type="button"
      class="orb"
      :title="t('overview.floating.expand')"
      :aria-label="t('overview.floating.expand')"
      @pointerdown="startDrag"
      @click="expandOrb"
    >
      <StatusDot :tone="hasAlert ? 'warn' : 'ok'" />
      <span class="orb-val tp-number">{{ usableCount }}/{{ activeAccounts.length }}</span>
    </button>

    <div v-else class="pill">
      <button
        type="button"
        class="grip"
        :title="t('overview.floating.drag')"
        :aria-label="t('overview.floating.drag')"
        @pointerdown="startDrag"
      >
        <Icon name="grip" :size="14" />
      </button>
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
      <button
        v-if="alertCount > 0"
        ref="alertTrigger"
        type="button"
        class="alert-btn"
        :title="t('overview.floating.alerts', { count: alertCount })"
        :aria-label="t('overview.floating.alerts', { count: alertCount })"
        @click="alertsOpen = !alertsOpen"
      >
        <Icon name="warn" :size="13" />
        <b class="tp-number">{{ alertCount }}</b>
      </button>
      <span class="divider" aria-hidden="true" />
      <div class="tools">
        <IconButton icon="sliders" :size="14" :label="t('overview.floating.customize')" @click="customizing = true" />
        <IconButton icon="dockdown" :size="14" :label="t('overview.floating.collapse')" @click="preferences.floatingMetricsCollapsed = true" />
      </div>
    </div>
  </aside>

  <Popover v-model:open="alertsOpen" :anchor="alertTrigger" :label="t('overview.floating.alertsTitle')" :width="380">
    <div class="alert-panel">
      <div class="alert-head">
        <b>{{ t('overview.floating.alertsTitle') }}</b>
        <UiButton
          v-if="coolingCount > 0 && allowed('accounts.manage')"
          kind="link"
          size="s"
          :loading="wakingAll"
          @click="wakeAllCooling"
        >
          {{ t('overview.floating.wakeAll', { count: coolingCount }) }}
        </UiButton>
      </div>
      <ul class="alert-list">
        <li v-for="finding in health.findings.slice(0, 5)" :key="`a:${finding.account.id}:${finding.kind}`">
          <button type="button" class="alert-row" @click="jumpAccount(finding.account.id)">
            <StatusDot :tone="finding.severity === 'error' ? 'error' : 'warn'" />
            <span class="alert-text">
              <b>{{ finding.account.name }}</b>
              <span class="tp-sub">{{ t(`accounts.health.kind.${finding.kind}`) }}</span>
            </span>
          </button>
        </li>
        <li v-for="proxy in badProxies.slice(0, 3)" :key="`p:${proxy.id}`">
          <button type="button" class="alert-row" @click="jumpProxy(proxy.id)">
            <StatusDot tone="error" />
            <span class="alert-text">
              <b>{{ proxy.name }}</b>
              <span class="tp-sub">{{ t('overview.alertProxies', { count: 1 }) }}</span>
            </span>
          </button>
        </li>
      </ul>
      <RouterLink v-if="alertCount > 6" :to="page('accounts')" class="tp-sub alert-more" @click="alertsOpen = false">
        {{ t('overview.floating.moreAlerts', { count: alertCount }) }}
      </RouterLink>
    </div>
  </Popover>

  <DashboardCustomizeSheet v-model:open="customizing" />
</template>

<style scoped>
.dock {
  position: fixed;
  z-index: var(--tp-z-drawer);
  animation: tp-view-in 0.28s var(--tp-spring);
}

.dock.dragging {
  animation: none;
  user-select: none;
}

/* Keep details and bulk-selection controls reachable where they overlap the floating metrics. */
body:has(.tp-drawer:not([inert])) .dock,
body:has(.tp-selection-toolbar) .dock:is(.corner-bl, .corner-br) {
  visibility: hidden;
}

.corner-br {
  right: 24px;
  bottom: 48px;
}

.corner-bl {
  left: 88px;
  bottom: 48px;
}

.corner-tr {
  top: 64px;
  right: 24px;
}

.corner-tl {
  top: 64px;
  left: 88px;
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
  cursor: grab;
  touch-action: none;
  transition:
    transform var(--tp-spring-time) var(--tp-spring),
    border-color 0.16s;
}

.orb:hover {
  transform: translateY(-2px);
  border-color: var(--tp-text-faint);
}

.orb:active {
  cursor: grabbing;
}

.pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 6px 5px 6px;
  border: 1px solid var(--tp-border);
  border-radius: 999px;
  background: color-mix(in srgb, var(--tp-surface) 86%, transparent);
  backdrop-filter: blur(18px) saturate(1.2);
  box-shadow: var(--tp-pop-shadow);
}

.grip {
  display: grid;
  flex: none;
  place-items: center;
  width: 24px;
  height: 28px;
  border-radius: 999px;
  color: var(--tp-text-faint);
  cursor: grab;
  touch-action: none;
}

.grip:hover {
  color: var(--tp-text-muted);
  background: var(--tp-soft);
}

.grip:active {
  cursor: grabbing;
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

.alert-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 26px;
  padding: 0 9px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--tp-warning) 16%, transparent);
  color: var(--tp-warning);
  font-size: 12px;
  cursor: pointer;
  transition: background-color 0.14s;
}

.alert-btn:hover {
  background: color-mix(in srgb, var(--tp-warning) 24%, transparent);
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

.alert-panel {
  display: grid;
  gap: 8px;
  padding: 6px;
}

.alert-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 4px;
}

.alert-head b {
  font-size: 13.5px;
  font-weight: 640;
}

.alert-list {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.alert-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border-radius: var(--tp-radius);
  text-align: left;
  cursor: pointer;
  transition: background-color 0.14s;
}

.alert-row:hover {
  background: var(--tp-soft);
}

.alert-text {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 1px;
}

.alert-text b {
  font-size: 13px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.alert-text .tp-sub {
  font-size: 12px;
}

.alert-more {
  padding: 4px 10px 2px;
  text-decoration: none;
}

.alert-more:hover {
  color: var(--tp-text);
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
