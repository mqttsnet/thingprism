<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useGatewayApps } from '@/features/gateway/api'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import Icon from '@/shared/ui/Icon.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { starterSteps, type StarterStep } from '../starter'

/** Live progressive workspace checklist shown for 1-2 account / starter workspaces; dismissible anytime. */
const props = defineProps<{
  accountCount: number
  proxyCount: number
  poolCount: number
}>()
const emit = defineEmits<{ dismiss: [] }>()

const router = useRouter()
const workspaceId = useWorkspaceId()
const { has } = useWorkspace()
const signIn = useSignInFlow()

const hasGateway = computed(() => has('gateway') && router.hasRoute('gateway'))
const gatewayApps = useGatewayApps(30_000, hasGateway)
const appCount = computed(() => gatewayApps.data.value?.length ?? 0)

const steps = computed(() =>
  starterSteps({
    accountCount: props.accountCount,
    proxyCount: props.proxyCount,
    poolCount: props.poolCount,
    gatewayAppCount: appCount.value,
    hasGateway: hasGateway.value,
  }),
)
const doneCount = computed(() => steps.value.filter((s) => s.done).length)

const page = (name: string) => ({ name, params: { workspaceId: workspaceId.value } })

function iconOf(id: StarterStep['id']): string {
  switch (id) {
    case 'secondAccount':
      return 'users'
    case 'proxy':
      return 'globe'
    case 'pool':
      return 'pool'
    case 'gateway':
      return 'gate'
  }
}

function detailOf(step: StarterStep): string {
  if (!step.done) return t(`overview.checklist.${step.id}.hint`)
  if (step.id === 'proxy') return t('overview.checklist.proxy.ready', { count: props.proxyCount })
  if (step.id === 'pool') return t('overview.checklist.pool.ready', { count: props.poolCount })
  if (step.id === 'gateway') return t('overview.checklist.gateway.ready', { count: appCount.value })
  return t('overview.checklist.done')
}

function run(step: StarterStep) {
  if (step.id === 'secondAccount') return signIn.open({ kind: 'add' })
  if (step.id === 'proxy') return router.push(page('proxies'))
  if (step.id === 'pool') return router.push(page('pools'))
  return router.push(page('gateway'))
}
</script>

<template>
  <section class="checklist" data-testid="starter-checklist">
    <header class="head">
      <div class="title-wrap">
        <h2>{{ t('overview.checklist.title') }}</h2>
        <span class="progress tp-sub tp-number">{{ t('overview.checklist.progress', { done: doneCount, total: steps.length }) }}</span>
      </div>
      <UiButton kind="link" @click="emit('dismiss')">{{ t('overview.checklist.dismiss') }}</UiButton>
    </header>
    <div class="grid">
      <button
        v-for="step in steps"
        :key="step.id"
        type="button"
        class="item"
        :class="{ done: step.done }"
        @click="run(step)"
      >
        <span class="badge">
          <Icon :name="step.done ? 'check' : iconOf(step.id)" :size="16" />
        </span>
        <span class="text">
          <b class="tp-strong">{{ t(`overview.checklist.${step.id}.title`) }}</b>
          <span class="tp-sub">{{ detailOf(step) }}</span>
        </span>
        <span class="go tp-sub">
          {{ step.done ? t('overview.checklist.done') : t(`overview.checklist.${step.id}.action`) }}
        </span>
      </button>
    </div>
  </section>
</template>

<style scoped>
.checklist {
  display: grid;
  gap: 10px;
  margin-top: 16px;
  padding-bottom: 12px;
}

.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.title-wrap {
  display: flex;
  align-items: baseline;
  gap: 10px;
}

h2 {
  margin: 0;
  color: var(--tp-text-muted);
  font-size: 13px;
  font-weight: 600;
}

.progress {
  font-size: 12px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 10px;
}

.item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 13px 14px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-m);
  background: var(--tp-surface);
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s,
    background-color 0.16s;
}

.item:hover {
  border-color: var(--tp-secondary);
  background: var(--tp-soft);
}

.item.done {
  background: var(--tp-soft);
}

.badge {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex: none;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft);
  color: var(--tp-text);
}

.item.done .badge {
  color: var(--tp-success);
}

.text {
  display: grid;
  flex: 1;
  min-width: 0;
  gap: 2px;
}

.text .tp-sub {
  font-size: 12px;
  line-height: 1.4;
}

.go {
  flex: none;
  font-size: 12px;
  white-space: nowrap;
}
</style>
