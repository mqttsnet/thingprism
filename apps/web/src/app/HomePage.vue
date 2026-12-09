<script setup lang="ts">
import { useQueries } from '@tanstack/vue-query'
import { IconCalendar, IconCheck, IconChevronRight, IconX } from '@tabler/icons-vue'
import { NButton, NCard, NProgress, NSkeleton } from 'naive-ui'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import PageHeader from '@/shared/ui/PageHeader.vue'

import { useSession } from './auth/session'
import { featureCommands, runCommand } from './commands'
import { dashboardPanels, dashboardStats, setupSteps, type SetupStep } from './dashboard'
import { atLeast } from './navigation'
import { pickFiles } from './pickFiles'
import { useWorkspace } from './useWorkspace'

/**
 * 工作台: what to do next. Quick actions, the setup checklist until it is done, counts that link to
 * their lists, and panels from features (continue editing, items waiting for the member…).
 */
const session = useSession()
const router = useRouter()
const { workspaceId, workspace, role } = useWorkspace()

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
  featureCommands.filter((c) => c.group === 'create' && atLeast(role.value, c.minRole)),
)

// ---------------------------------------------------------------- stats

const stats = computed(() => dashboardStats.filter((s) => atLeast(role.value, s.minRole)))
const statQueries = useQueries({
  queries: computed(() =>
    stats.value.map((stat) => ({
      queryKey: ['dashboard-stat', stat.id, workspaceId.value],
      queryFn: () => stat.fetch(workspaceId.value),
      staleTime: 15_000,
    })),
  ),
})

// ---------------------------------------------------------------- setup checklist

const DISMISS_KEY = computed(() => `thingprism.setup.hidden.${workspaceId.value}`)
const dismissed = ref(globalThis.localStorage?.getItem(DISMISS_KEY.value) === '1')
const stepQueries = useQueries({
  queries: computed(() =>
    setupSteps.map((step) => ({
      queryKey: ['setup-step', step.id, workspaceId.value],
      queryFn: () => step.check(workspaceId.value),
      staleTime: 15_000,
    })),
  ),
})
const stepStates = computed(() =>
  setupSteps.map((step, index) => ({
    step,
    done: stepQueries.value[index]?.data === true,
    loading: stepQueries.value[index]?.isPending ?? true,
    canAct: atLeast(role.value, step.doneBy),
  })),
)
const doneCount = computed(() => stepStates.value.filter((s) => s.done).length)
const showSetup = computed(
  () => !dismissed.value && setupSteps.length > 0 && !stepStates.value.some((s) => s.loading) && doneCount.value < setupSteps.length,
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

const panels = computed(() => dashboardPanels.filter((p) => atLeast(role.value, p.minRole)))
</script>

<template>
  <PageHeader title="工作台" :trail="[workspace?.name ?? '']">
    <template #actions>
      <span class="date-chip"><IconCalendar :size="18" stroke="1.6" />{{ today }}</span>
    </template>
  </PageHeader>

  <div class="dashboard">
    <NCard class="hello">
      <div class="hello-body">
        <div>
          <p class="eyebrow">{{ greeting }}，{{ session.user?.display_name }}</p>
          <h2>今天想做点什么？</h2>
        </div>
        <div v-if="quickActions.length" class="quick">
          <button
            v-for="action in quickActions"
            :key="action.id"
            type="button"
            class="quick-action"
            @click="runCommand(action, context)"
          >
            <span class="quick-icon"><component :is="action.icon" :size="22" stroke="1.6" /></span>
            <strong>{{ action.label }}</strong>
            <span v-if="action.hint" class="tp-muted">{{ action.hint }}</span>
          </button>
        </div>
      </div>
    </NCard>

    <NCard v-if="showSetup" class="setup" data-testid="setup-checklist">
      <div class="setup-head">
        <div>
          <h3>开始使用</h3>
          <p class="tp-muted">完成这几步，就能走通从写作到发布的主路径。</p>
        </div>
        <NProgress type="circle" :percentage="Math.round((doneCount / setupSteps.length) * 100)" :stroke-width="10" class="ring">
          <span class="ring-text">{{ doneCount }}/{{ setupSteps.length }}</span>
        </NProgress>
        <NButton quaternary circle size="small" aria-label="隐藏开始使用" @click="hideSetup">
          <template #icon><IconX :size="16" /></template>
        </NButton>
      </div>
      <ol class="steps">
        <li v-for="{ step, done, canAct } in stepStates" :key="step.id" :class="{ done }" data-testid="setup-step" :data-done="done">
          <span class="check"><IconCheck v-if="done" :size="14" stroke="3" /></span>
          <div class="step-text">
            <strong>{{ step.label }}</strong>
            <span class="tp-muted">{{ canAct ? step.hint : (step.waitingHint ?? step.hint) }}</span>
          </div>
          <NButton v-if="!done && canAct" size="small" secondary @click="act(step)">{{ step.action.label }}</NButton>
        </li>
      </ol>
    </NCard>

    <div class="stats">
      <RouterLink v-for="(stat, index) in stats" :key="stat.id" :to="stat.to(workspaceId)" class="stat" data-testid="stat">
        <span class="tp-badge" :style="{ background: `var(--tp-${stat.tone ?? 'primary'}-soft)`, color: `var(--tp-${stat.tone ?? 'primary'})` }">
          <component :is="stat.icon" :size="22" stroke="1.6" />
        </span>
        <span class="stat-text">
          <span class="tp-muted">{{ stat.label }}</span>
          <NSkeleton v-if="statQueries[index]?.isPending" text style="width: 40px" />
          <strong v-else>{{ statQueries[index]?.data ?? '—' }}</strong>
        </span>
        <IconChevronRight :size="18" class="tp-muted go" />
      </RouterLink>
    </div>

    <div class="panels">
      <NCard v-for="panel in panels" :key="panel.id" :title="panel.title" :class="{ wide: panel.wide }" class="panel">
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

.hello-body {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.eyebrow {
  font-size: 14px;
  font-weight: 600;
  color: var(--tp-primary);
}

h2 {
  margin-top: 4px;
  font-size: 22px;
  font-weight: 700;
  color: var(--tp-text);
}

.quick {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 12px;
}

.quick-action {
  display: grid;
  grid-template-columns: auto 1fr;
  grid-template-rows: auto auto;
  column-gap: 12px;
  align-items: center;
  padding: 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius);
  background: transparent;
  color: var(--tp-text);
  font: inherit;
  text-align: left;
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
  grid-row: span 2;
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: var(--tp-primary-soft);
  color: var(--tp-primary);
}

.quick-action span.tp-muted {
  font-size: 12px;
}

.setup-head {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 12px;
}

.setup-head > div:first-child {
  flex: 1;
}

h3 {
  font-size: 16px;
}

.ring {
  width: 56px;
}

.ring-text {
  font-size: 12px;
  font-weight: 600;
}

.steps {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.steps li {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.check {
  flex: none;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border: 2px solid var(--tp-border);
  border-radius: 50%;
  color: #fff;
}

.done .check {
  border-color: var(--tp-success);
  background: var(--tp-success);
}

.done strong {
  text-decoration: line-through;
  color: var(--tp-text-muted);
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
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 16px;
}

.stat {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 18px;
  border-radius: var(--tp-radius);
  background: var(--tp-surface);
  box-shadow: var(--tp-card-shadow);
  color: inherit;
  text-decoration: none;
}

.stat:hover .go {
  color: var(--tp-primary);
}

.stat-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.stat-text strong {
  font-size: 22px;
  font-weight: 700;
  color: var(--tp-text);
}

.panels {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 20px;
}

.panel {
  grid-column: span 1;
}

.panel.wide {
  grid-column: span 2;
}

@container (max-width: 900px) {
  .panels {
    grid-template-columns: minmax(0, 1fr);
  }

  .panel.wide {
    grid-column: span 1;
  }
}
</style>
