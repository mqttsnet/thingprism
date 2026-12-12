<script setup lang="ts">
import { useQueries } from '@tanstack/vue-query'
import {
  IconAlertCircle,
  IconAlertTriangle,
  IconCalendar,
  IconCheck,
  IconChevronRight,
  IconCircleCheck,
  IconInfoCircle,
  IconX,
} from '@tabler/icons-vue'
import { NButton, NCard, NProgress, NSkeleton } from 'naive-ui'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import PageHeader from '@/shared/ui/PageHeader.vue'

import { useSession } from './auth/session'
import { featureCommands, runCommand } from './commands'
import {
  attentionSources,
  attentionSummary,
  dashboardPanels,
  dashboardStats,
  setupSteps,
  statValue,
  type AttentionItem,
  type SetupStep,
} from './dashboard'
import { atLeast } from './navigation'
import { enabled } from './workspaceFeatures'
import { pickFiles } from './pickFiles'
import { useWorkspace } from './useWorkspace'

/**
 * 工作台: what needs a hand now, what goes out next, and where to start. Every part comes from the
 * features' dashboard.ts; this page only lays them out.
 */
const session = useSession()
const router = useRouter()
const { workspaceId, workspace, role, features } = useWorkspace()
/** Whether a dashboard item is for this member, in this workspace. */
const shown = (item: { minRole?: Parameters<typeof atLeast>[1]; feature?: Parameters<typeof enabled>[0] }) =>
  atLeast(role.value, item.minRole) && enabled(item.feature, features.value)

const today = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }).format(new Date())
const greeting = (() => {
  const hour = new Date().getHours()
  if (hour < 6) return '夜深了'
  if (hour < 11) return '早上好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
})()

const context = computed(() => ({ workspaceId: workspaceId.value, router, pickFiles }))
const quickActions = computed(() =>
  featureCommands.filter((c) => c.group === 'create' && shown(c)),
)

// ---------------------------------------------------------------- 需要处理

const sources = computed(() => attentionSources.filter(shown))
const attentionQueries = useQueries({
  queries: computed(() =>
    sources.value.map((source) => ({
      queryKey: ['dashboard-attention', source.id, workspaceId.value],
      queryFn: () => source.fetch(workspaceId.value),
      staleTime: 15_000,
      refetchInterval: 30_000,
    })),
  ),
})
const TONE_RANK: Record<AttentionItem['tone'], number> = { error: 0, warning: 1, info: 2 }
const TONE_ICON = { error: IconAlertCircle, warning: IconAlertTriangle, info: IconInfoCircle }
const attentionLoading = computed(() => attentionQueries.value.some((q) => q.isPending))
const attention = computed(() =>
  attentionQueries.value.flatMap((q) => q.data ?? []).sort((a, b) => TONE_RANK[a.tone] - TONE_RANK[b.tone]),
)
const headline = computed(() => (attentionLoading.value ? '今天想做点什么？' : attentionSummary(attention.value)))

// ---------------------------------------------------------------- stats

const stats = computed(() => dashboardStats.filter(shown))
const statQueries = useQueries({
  queries: computed(() =>
    stats.value.map((stat) => ({
      queryKey: ['dashboard-stat', stat.id, workspaceId.value],
      queryFn: () => stat.fetch(workspaceId.value),
      staleTime: 15_000,
    })),
  ),
})
const statValues = computed(() => statQueries.value.map((q) => statValue(q.data)))

/** Points of a small trend line in a 80×28 box, highest value at the top. */
function sparkline(trend: number[]): string {
  const max = Math.max(1, ...trend)
  const step = trend.length > 1 ? 80 / (trend.length - 1) : 0
  return trend.map((v, i) => `${(i * step).toFixed(1)},${(26 - (v / max) * 24).toFixed(1)}`).join(' ')
}

// ---------------------------------------------------------------- setup checklist

const DISMISS_KEY = computed(() => `thingprism.setup.hidden.${workspaceId.value}`)
const dismissed = ref(globalThis.localStorage?.getItem(DISMISS_KEY.value) === '1')
const steps = computed(() => setupSteps.filter((step) => enabled(step.feature, features.value)))
const stepQueries = useQueries({
  queries: computed(() =>
    steps.value.map((step) => ({
      queryKey: ['setup-step', step.id, workspaceId.value],
      queryFn: () => step.check(workspaceId.value),
      staleTime: 15_000,
    })),
  ),
})
const stepStates = computed(() =>
  steps.value.map((step, index) => ({
      step,
      done: stepQueries.value[index]?.data === true,
      loading: stepQueries.value[index]?.isPending ?? true,
      canAct: atLeast(role.value, step.doneBy),
    })),
)
// What is left stays in view; finished steps shrink to one line underneath.
const todo = computed(() => stepStates.value.filter((s) => !s.done))
const finished = computed(() => stepStates.value.filter((s) => s.done))
const doneCount = computed(() => stepStates.value.filter((s) => s.done).length)
const showSetup = computed(
  () =>
    !dismissed.value && steps.value.length > 0 && !stepStates.value.some((s) => s.loading) && doneCount.value < steps.value.length,
)

function hideSetup() {
  dismissed.value = true
  globalThis.localStorage?.setItem(DISMISS_KEY.value, '1')
}

function act(step: SetupStep) {
  const command = step.action.command && featureCommands.find((c) => c.id === step.action.command)
  if (command) void runCommand(command, context.value)
  else if (step.action.to) void router.push(step.action.to(workspaceId.value))
}

// ---------------------------------------------------------------- panels

const panels = computed(() => dashboardPanels.filter(shown))

/**
 * The panels sit three to a row after 需要处理 (two columns wide). The last one widens to the end of
 * its row, so a row that comes out short leaves no hole on the right.
 */
const COLUMNS = 3
const lastSpan = computed(() => {
  let used = 2
  for (const panel of panels.value) {
    const span = panel.wide ? 2 : 1
    used = used % COLUMNS + span > COLUMNS ? span : (used % COLUMNS) + span
  }
  const last = panels.value.at(-1)
  const own = last?.wide ? 2 : 1
  return own + (COLUMNS - used)
})
</script>

<template>
  <PageHeader title="工作台" :trail="[workspace?.name ?? '']">
    <template #actions>
      <span class="date-chip"><IconCalendar :size="18" stroke="1.6" />{{ today }}</span>
    </template>
  </PageHeader>

  <div class="dashboard">
    <NCard class="hello" size="small">
      <p class="eyebrow">{{ greeting }}，{{ session.user?.display_name }}</p>
      <h2 data-testid="workbench-headline">{{ headline }}</h2>
      <div v-if="quickActions.length" class="quick">
        <button
          v-for="action in quickActions"
          :key="action.id"
          type="button"
          class="quick-action"
          :title="action.hint"
          @click="runCommand(action, context)"
        >
          <span class="quick-icon"><component :is="action.icon" :size="18" stroke="1.7" /></span>
          {{ action.label }}
        </button>
      </div>
    </NCard>

    <NCard v-if="showSetup" class="setup" size="small" data-testid="setup-checklist">
      <div class="setup-head">
        <h3>开始使用</h3>
        <span class="tp-muted small">完成这几步，就能走通从写作到发布的主路径</span>
        <span class="progress">
          <NProgress type="line" :percentage="Math.round((doneCount / steps.length) * 100)" :show-indicator="false" :height="6" />
          <span class="small">{{ doneCount }}/{{ steps.length }}</span>
        </span>
        <NButton quaternary circle size="small" aria-label="隐藏开始使用" @click="hideSetup">
          <template #icon><IconX :size="16" /></template>
        </NButton>
      </div>
      <ol class="steps">
        <li v-for="{ step, canAct } in todo" :key="step.id" data-testid="setup-step" data-done="false">
          <span class="check" />
          <div class="step-text">
            <strong>{{ step.label }}</strong>
            <span class="tp-muted">{{ canAct ? step.hint : (step.waitingHint ?? step.hint) }}</span>
          </div>
          <NButton v-if="canAct" size="small" secondary @click="act(step)">{{ step.action.label }}</NButton>
        </li>
      </ol>
      <ul v-if="finished.length" class="finished">
        <li class="tp-muted small">已完成</li>
        <li v-for="{ step } in finished" :key="step.id" class="done" data-testid="setup-step" data-done="true">
          <span class="check"><IconCheck :size="10" stroke="3" /></span>{{ step.label }}
        </li>
      </ul>
    </NCard>

    <div class="stats">
      <RouterLink v-for="(stat, index) in stats" :key="stat.id" :to="stat.to(workspaceId)" class="stat" data-testid="stat">
        <span class="stat-top">
          <span class="tp-badge" :style="{ background: `var(--tp-${stat.tone ?? 'primary'}-soft)`, color: `var(--tp-${stat.tone ?? 'primary'})` }">
            <component :is="stat.icon" :size="20" stroke="1.6" />
          </span>
          <svg
            v-if="statValues[index]?.trend?.length"
            class="trend"
            viewBox="0 0 80 28"
            role="img"
            :aria-label="`每天：${statValues[index]!.trend!.join('、')}`"
            :style="{ color: `var(--tp-${stat.tone ?? 'primary'})` }"
          >
            <title>{{ `每天：${statValues[index]!.trend!.join('、')}` }}</title>
            <polyline :points="sparkline(statValues[index]!.trend!)" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
          </svg>
          <IconChevronRight v-else :size="18" class="tp-muted go" />
        </span>
        <span class="tp-muted label">{{ stat.label }}</span>
        <span class="value">
          <NSkeleton v-if="statQueries[index]?.isPending" text style="width: 40px" />
          <strong v-else>{{ statValues[index]?.value ?? '—' }}</strong>
          <span v-if="statValues[index]?.hint" class="tp-muted hint">{{ statValues[index]?.hint }}</span>
        </span>
      </RouterLink>
    </div>

    <div class="panels">
      <NCard class="panel wide attention" title="需要处理" data-testid="attention">
        <NSkeleton v-if="attentionLoading" text :repeat="3" />
        <div v-else-if="!attention.length" class="all-good">
          <span class="ok"><IconCircleCheck :size="26" stroke="1.6" /></span>
          <div>
            <strong>没有需要你处理的事</strong>
            <p class="tp-muted small">账号、发布和平台稿都正常。有问题时会出现在这里。</p>
          </div>
        </div>
        <ul v-else class="items">
          <li v-for="item in attention" :key="item.id" :class="item.tone" data-testid="attention-item">
            <span class="tone"><component :is="TONE_ICON[item.tone]" :size="18" stroke="1.8" /></span>
            <div class="item-text">
              <strong>{{ item.label }}</strong>
              <span v-if="item.hint" class="tp-muted small">{{ item.hint }}</span>
            </div>
            <RouterLink :to="item.to">
              <NButton size="small" :type="item.tone === 'error' ? 'error' : item.tone === 'warning' ? 'warning' : 'default'" secondary>
                {{ item.action }}
              </NButton>
            </RouterLink>
          </li>
        </ul>
      </NCard>
      <NCard
        v-for="(panel, index) in panels"
        :key="panel.id"
        :title="panel.title"
        :class="{ wide: panel.wide, [`span-${lastSpan}`]: index === panels.length - 1 }"
        class="panel"
      >
        <component :is="panel.component" :workspace-id="workspaceId" />
      </NCard>
    </div>
  </div>
</template>

<style scoped>
.date-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 36px;
  padding: 0 14px;
  border-radius: 7px;
  background: var(--tp-secondary-soft);
  color: var(--tp-secondary);
  font-weight: 600;
  font-size: 14px;
}

/* Columns follow the width of the content area, not the window: the sidebar may be open or not. */
.dashboard {
  container-type: inline-size;
  display: grid;
  gap: 20px;
}

p,
h2,
h3 {
  margin: 0;
}

.small {
  font-size: 12px;
}

.eyebrow {
  font-size: 13px;
  font-weight: 600;
  color: var(--tp-primary);
}

h2 {
  margin-top: 2px;
  font-size: 20px;
  font-weight: 700;
  color: var(--tp-text);
}

.quick {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.quick-action {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 38px;
  padding: 0 14px 0 6px;
  border: 1px solid var(--tp-border);
  border-radius: 19px;
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.15s, background-color 0.15s;
}

.quick-action:hover {
  border-color: var(--tp-primary);
  background: var(--tp-primary-soft);
}

.quick-action:focus-visible {
  outline: 2px solid var(--tp-primary);
  outline-offset: 2px;
}

.quick-icon {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--tp-primary-soft);
  color: var(--tp-primary);
}

.setup-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  margin-bottom: 10px;
}

h3 {
  font-size: 15px;
}

.progress {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  font-weight: 600;
  white-space: nowrap;
}

.progress .n-progress {
  width: 120px;
}

.steps {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.steps li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.finished {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 16px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.finished .done {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--tp-text-muted);
  font-size: 13px;
}

.check {
  flex: none;
  display: grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border: 2px solid var(--tp-border);
  border-radius: 50%;
  color: #fff;
}

.done .check {
  width: 16px;
  height: 16px;
  border-color: var(--tp-success);
  background: var(--tp-success);
}

.step-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.step-text span {
  font-size: 12px;
}

.stats {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 16px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding: 14px 16px;
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
  color: inherit;
  text-decoration: none;
}

.stat-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.stat:hover .go {
  color: var(--tp-primary);
}

.label {
  font-size: 13px;
  white-space: nowrap;
}

.value {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0 8px;
}

.value strong {
  font-size: 22px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--tp-text);
}

.value .hint {
  font-size: 12px;
  white-space: nowrap;
}

.trend {
  flex: none;
  width: 64px;
  height: 28px;
  overflow: visible;
}

.panels {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 20px;
}

.panel {
  grid-column: span 1;
}

.panel.wide,
.panel.span-2 {
  grid-column: span 2;
}

.panel.span-3 {
  grid-column: span 3;
}

.all-good {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 8px 0;
}

.all-good .ok {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: var(--tp-success-soft);
  color: var(--tp-success);
}

.items {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.items li {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.tone {
  flex: none;
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 50%;
}

.error .tone {
  background: var(--tp-error-soft);
  color: var(--tp-error);
}

.warning .tone {
  background: var(--tp-warning-soft);
  color: var(--tp-warning);
}

.info .tone {
  background: var(--tp-info-soft);
  color: var(--tp-info);
}

.item-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

@container (max-width: 900px) {
  .panels {
    grid-template-columns: minmax(0, 1fr);
  }

  .panel.wide,
  .panel.span-2,
  .panel.span-3 {
    grid-column: span 1;
  }
}
</style>
