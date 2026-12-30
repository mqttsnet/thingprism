<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import type { Account } from '@/features/accounts/api'
import { clientAuthSummaries } from '@/features/accounts/clientAuth'
import { useAccountColors } from '@/features/accounts/colors'
import { leadWindow, windowValue } from '@/features/accounts/quota'
import { needsAttention, type StateContext } from '@/features/accounts/state'
import { useAccountActions } from '@/features/accounts/useAccountActions'
import { useVendors } from '@/features/accounts/vendors'
import { useInstances } from '@/features/instances/api'
import type { Proxy } from '@/features/proxies/api'
import { exitOf, isProblem } from '@/features/proxies/state'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import Flag from '@/shared/ui/Flag.vue'
import Icon from '@/shared/ui/Icon.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import UiButton from '@/shared/ui/UiButton.vue'

/**
 * Slim utility bar harmonised with the prototype's clean restraint:
 * - Surfaces a single compact attention row only when proxies, accounts, cooldowns, or windows need action.
 * - Offers 1-click AI client authorized-account switching and direct Chat tab launch pills in one tight row.
 */
const props = defineProps<{
  accounts: readonly Account[]
  proxies: ReadonlyMap<string, Proxy>
  context: StateContext
}>()
const emit = defineEmits<{ switchClient: [providerId: string] }>()

const router = useRouter()
const workspaceId = useWorkspaceId()
const { allowed } = useWorkspace()
const instances = useInstances()
const accountActions = useAccountActions()
const { providers, providerIcon, vendorIcon, vendorById } = useVendors()
const hex = useAccountColors()

const waking = ref(false)

const activeAccounts = computed(() => props.accounts.filter((a) => a.status !== 'paused'))
const coolingAccounts = computed(() => {
  const nowMs = props.context.now.getTime()
  return activeAccounts.value.filter(
    (a) => (a.cooldown_until && new Date(a.cooldown_until).getTime() > nowMs) || (a.resting_models?.length ?? 0) > 0,
  )
})

const proxyProblems = computed(() => [...props.proxies.values()].filter(isProblem).length)
const accountProblems = computed(() => activeAccounts.value.filter((a) => needsAttention(a, props.context)).length)
const failedWindows = computed(() => (instances.data.value ?? []).filter((w) => w.state === 'failed').length)
const waitingWindows = computed(() => (instances.data.value ?? []).filter((w) => w.state === 'waiting').length)
const hasAlerts = computed(
  () =>
    proxyProblems.value > 0 ||
    accountProblems.value > 0 ||
    failedWindows.value > 0 ||
    waitingWindows.value > 0 ||
    coolingAccounts.value.length > 0,
)

/** AI CLI/client tools that have 2+ authorized accounts ready for 1-click switching from Overview. */
const switchableClients = computed(() =>
  clientAuthSummaries(providers.value, props.accounts, instances.data.value ?? [])
    .filter((summary) => summary.entries.length >= 2)
    .slice(0, 4),
)

const chatAccounts = computed(() =>
  activeAccounts.value
    .filter((a) => vendorById.value.get(a.vendor_id)?.chat || a.logins.some((l) => l.use === 'chat'))
    .slice(0, 6),
)

const hasShortcuts = computed(
  () => switchableClients.value.length > 0 || (chatAccounts.value.length > 0 && router.hasRoute('chat')),
)
const shown = computed(() => hasAlerts.value || hasShortcuts.value)

const page = (name: string, query?: Record<string, string>) => ({
  name,
  params: { workspaceId: workspaceId.value },
  query,
})

function quotaOf(account: Account): string {
  const lead = leadWindow(account)
  if (!lead || (lead.remaining == null && !lead.amount)) return ''
  return windowValue(lead)
}

function flagOf(account: Account): string | undefined {
  const proxy = account.proxy_id ? props.proxies.get(account.proxy_id) : undefined
  return proxy ? (exitOf(proxy)?.country ?? undefined) : undefined
}

async function wakeAllCooling() {
  if (!coolingAccounts.value.length) return
  waking.value = true
  await accountActions.wake(coolingAccounts.value)
  waking.value = false
}
</script>

<template>
  <div v-if="shown" class="strip">
    <div v-if="hasAlerts" class="todo-bar">
      <div class="todo-items">
        <button v-if="waitingWindows" type="button" class="pill" @click="router.push(page('instances'))">
          <StatusDot tone="warn" />
          <span>{{ t('overview.alertWaiting', { count: waitingWindows }) }}</span>
        </button>
        <button v-if="proxyProblems" type="button" class="pill" @click="router.push(page('proxies'))">
          <StatusDot tone="error" />
          <span>{{ t('overview.alertProxies', { count: proxyProblems }) }}</span>
        </button>
        <button v-if="accountProblems" type="button" class="pill" @click="router.push(page('accounts'))">
          <StatusDot tone="warn" />
          <span>{{ t('overview.alertAccounts', { count: accountProblems }) }}</span>
        </button>
        <button v-if="failedWindows" type="button" class="pill" @click="router.push(page('instances'))">
          <StatusDot tone="error" />
          <span>{{ t('overview.alertWindows', { count: failedWindows }) }}</span>
        </button>
        <span v-if="coolingAccounts.length" class="cool-inline">
          <StatusDot tone="warn" />
          <span>{{ t('overview.metrics.cooling', { count: coolingAccounts.length }) }}</span>
          <UiButton
            v-if="allowed('accounts.manage')"
            kind="link"
            size="s"
            :loading="waking"
            @click="wakeAllCooling"
          >
            {{ t('overview.wakeCooling') }}
          </UiButton>
        </span>
      </div>
    </div>

    <div v-if="hasShortcuts" class="shortcuts">
      <template v-if="switchableClients.length">
        <span class="label tp-sub">{{ t('overview.quickSwitch') }}</span>
        <div class="chips">
          <button
            v-for="item in switchableClients"
            :key="item.provider.id"
            type="button"
            class="chip"
            :title="t('overview.switchClientHint', { tool: item.provider.name })"
            @click="emit('switchClient', item.provider.id)"
          >
            <Icon :name="providerIcon(item.provider.id) ?? 'run'" :size="14" />
            <i
              v-if="item.active"
              class="hue"
              :style="{ background: hex(item.active.account.color) }"
              aria-hidden="true"
            />
            <span class="name tp-ellipsis">{{ item.active?.account.name ?? item.provider.name }}</span>
            <span v-if="item.active?.remainingPercent != null" class="quota tp-number">
              {{ item.active.remainingPercent }}%
            </span>
            <Icon name="swap" :size="12" class="swap-icon" />
          </button>
        </div>
      </template>

      <template v-if="chatAccounts.length && router.hasRoute('chat')">
        <span v-if="switchableClients.length" class="sep" aria-hidden="true" />
        <span class="label tp-sub">{{ t('overview.quickChat') }}</span>
        <div class="chips">
          <button
            v-for="account in chatAccounts"
            :key="account.id"
            type="button"
            class="chip"
            :title="t('overview.openChat', { name: account.name })"
            @click="router.push(page('chat', { id: account.id }))"
          >
            <Icon :name="vendorIcon(account.vendor_id)" :size="14" />
            <i class="hue" :style="{ background: hex(account.color) }" aria-hidden="true" />
            <span class="name tp-ellipsis">{{ account.name }}</span>
            <Flag v-if="flagOf(account)" :country="flagOf(account)" size="xs" />
            <span v-if="quotaOf(account)" class="quota tp-number">{{ quotaOf(account) }}</span>
          </button>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.strip {
  display: grid;
  flex: none;
  gap: 7px;
  margin-top: 10px;
}

.todo-bar {
  display: flex;
  align-items: center;
  padding: 5px 10px;
  border-radius: var(--tp-radius);
  background: var(--tp-soft);
}

.todo-items {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
}

.cool-inline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--tp-text-muted);
  font-size: 12.5px;
}

.shortcuts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
}

.label {
  flex: none;
  font-size: 12px;
}

.sep {
  width: 1px;
  height: 14px;
  margin: 0 2px;
  background: var(--tp-border);
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 8px;
  border-radius: var(--tp-radius-s);
  color: var(--tp-text);
  font-size: 12.5px;
  cursor: pointer;
  transition: background-color 0.14s;
}

.pill:hover {
  background: var(--tp-soft-strong);
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 224px;
  height: 28px;
  padding: 0 9px;
  border-radius: var(--tp-radius-m);
  background: var(--tp-soft);
  color: var(--tp-text);
  font-size: 12.5px;
  cursor: pointer;
  transition:
    background-color 0.15s,
    transform var(--tp-spring-time) var(--tp-spring);
}

.chip:hover {
  background: var(--tp-soft-strong);
}

.chip:active {
  transform: scale(0.97);
  transition-duration: 0.06s;
}

.hue {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
}

.name {
  min-width: 0;
  font-weight: 500;
}

.quota {
  color: var(--tp-text-muted);
  font-size: 11.5px;
}

.swap-icon {
  flex: none;
  color: var(--tp-text-muted);
}
</style>
