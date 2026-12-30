<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useWorkspace } from '@/app/useWorkspace'
import type { Account } from '@/features/accounts/api'
import {
  burnProjection,
  expectedRemaining,
  isStaleQuota,
  metered,
  paceOf,
  paceText,
  projectionText,
  resetText,
  windowLabel,
} from '@/features/accounts/quota'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { accountState, meterColor, stateText, tableWindows, type StateContext } from '@/features/accounts/state'
import { useAccountActions } from '@/features/accounts/useAccountActions'
import { useAccountRights } from '@/features/accounts/useAccountRights'
import { useVendors } from '@/features/accounts/vendors'
import { useLaunch } from '@/features/instances/useLaunch'
import type { Proxy } from '@/features/proxies/api'
import { exitOf } from '@/features/proxies/state'
import { placeText } from '@/features/proxies/texts'
import { useWorkspaceId } from '@/shared/api/workspace'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { untilText } from '@/shared/lib/time'
import Flag from '@/shared/ui/Flag.vue'
import Meter from '@/shared/ui/Meter.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { primaryActionFor } from '../starter'

/** Rich workbench shown when a user has a single active account, replacing an empty flow diagram. */
const props = defineProps<{
  account: Account
  proxy: Proxy | undefined
  context: StateContext
  today: number | undefined
}>()
const emit = defineEmits<{ showFlow: [] }>()

const router = useRouter()
const workspaceId = useWorkspaceId()
const { has } = useWorkspace()
const { vendorIcon, vendorLabel, vendorById, providerById } = useVendors()
const rights = useAccountRights()
const accountActions = useAccountActions()
const signIn = useSignInFlow()
const { launchAccount } = useLaunch()

const state = computed(() => accountState(props.account, props.context))
const vendor = computed(() => vendorById.value.get(props.account.vendor_id))
const windows = computed(() => tableWindows(props.account))
const byUse = computed(() => metered(props.account))
const stale = computed(() => isStaleQuota(props.account.quota))
const exit = computed(() => (props.proxy ? exitOf(props.proxy) : null))
const editable = computed(() => rights.mayChange(props.account))
const cooling = computed(
  () => !!props.account.cooldown_until && new Date(props.account.cooldown_until).getTime() > props.context.now.getTime(),
)

const primary = computed(() =>
  primaryActionFor(props.account, state.value, vendor.value, router.hasRoute('chat'), has('gateway') && router.hasRoute('gateway')),
)

const page = (name: string, query?: Record<string, string>) => ({ name, params: { workspaceId: workspaceId.value }, query })

const refreshing = ref(false)
async function refreshOne() {
  refreshing.value = true
  await accountActions.refresh([props.account])
  refreshing.value = false
}

function runPrimary() {
  if (primary.value === 'relogin') {
    return signIn.open({ kind: 'login', account: props.account, use: providerById.value.get(props.account.provider)?.use ?? 'work' })
  }
  if (primary.value === 'proxy') {
    return router.push(page('proxies', props.account.proxy_id ? { id: props.account.proxy_id } : undefined))
  }
  if (primary.value === 'chat') {
    return router.push(page('chat', { id: props.account.id }))
  }
  if (primary.value === 'gateway') {
    return router.push(page('gateway'))
  }
  return launchAccount(props.account)
}

const primaryMeta = computed(() => {
  switch (primary.value) {
    case 'relogin':
      return { icon: 'key', label: t('accounts.signInAgain') }
    case 'proxy':
      return { icon: 'globe', label: t('overview.spotlight.configureProxy') }
    case 'chat':
      return { icon: 'chat', label: t('overview.openChat', { name: props.account.name }) }
    case 'gateway':
      return { icon: 'gate', label: t('overview.spotlight.openGateway') }
    default:
      return { icon: 'play', label: t('overview.start', { name: props.account.name }) }
  }
})
</script>

<template>
  <section class="spotlight" data-testid="single-account-spotlight">
    <header class="head">
      <Tile :icon="vendorIcon(account.vendor_id)" size="l" />
      <div class="identity">
        <div class="title-row">
          <b class="tp-strong name tp-ellipsis">{{ account.name }}</b>
          <span class="tag">{{ t('overview.spotlight.badge') }}</span>
        </div>
        <div class="meta tp-sub">
          <StatusDot :tone="state.tone" />
          <span>{{ vendorLabel(account.vendor_id) }} · {{ stateText(state, account) }}</span>
          <template v-if="proxy">
            <span>·</span>
            <Flag v-if="exit?.country" :country="exit.country" size="xs" />
            <span>{{ placeText(exit) || t('overview.spotlight.proxyExit', { name: proxy.name }) }}</span>
          </template>
          <template v-else>
            <span>·</span>
            <span>{{ t('overview.spotlight.proxyDirect') }}</span>
          </template>
        </div>
      </div>
      <div class="head-links">
        <UiButton kind="link" @click="emit('showFlow')">{{ t('overview.spotlight.showFlow') }}</UiButton>
        <RouterLink :to="page('accounts', { id: account.id })" class="detail-link tp-sub">
          {{ t('overview.spotlight.viewDetails') }}
        </RouterLink>
      </div>
    </header>

    <div v-if="cooling && account.cooldown_until" class="cooldown">
      <span class="tp-sub">
        {{ t('accounts.drawer.cooldownBanner', { when: untilText(account.cooldown_until, context.now) }) }}
        <template v-if="account.cooldown_reason"> · {{ reasonText(account.cooldown_reason) }}</template>
      </span>
      <UiButton v-if="editable" kind="link" @click="accountActions.wakeOne(account)">{{ t('accounts.action.wake') }}</UiButton>
    </div>

    <div v-if="windows.length" class="windows">
      <div v-for="w in windows" :key="w.kind" class="window-box">
        <div class="window-top">
          <span class="tp-sub">{{ windowLabel(account.provider, w, 'long') }}</span>
          <b class="tp-number pct">
            <template v-if="w.amount">{{ w.amount }}</template>
            <template v-else-if="w.remaining != null">{{ w.remaining }}<small>%</small></template>
            <template v-else>{{ t('common.unknown') }}</template>
          </b>
        </div>
        <Meter
          :value="w.remaining"
          :label="windowLabel(account.provider, w, 'long')"
          :color="meterColor(account, w.remaining ?? null, context.lowPercent)"
          :marker="expectedRemaining(w, context.now)"
          :stale="stale"
          :height="6"
        />
        <div class="window-foot tp-sub tp-number">
          <span>{{ resetText(w, context.now) }}</span>
          <span v-if="paceText(w, context.now)" :class="{ 'tp-warn': paceOf(w, context.now)?.kind === 'fast' }">
            {{ paceText(w, context.now) }}
          </span>
          <span v-if="projectionText(w, context.now)" :class="{ 'tp-warn': burnProjection(w, context.now)?.kind === 'exhausts' }">
            {{ projectionText(w, context.now) }}
          </span>
        </div>
      </div>
    </div>

    <div v-else-if="byUse" class="api-box">
      <div>
        <span class="tp-sub">{{ t('quota.meteredToday') }}</span>
        <b class="tp-number pct">{{ formatTokens(today ?? 0) }}</b>
      </div>
      <p class="tp-sub">{{ t('overview.spotlight.connectGatewayHint') }}</p>
    </div>

    <p v-else class="tp-sub empty-quota">{{ t('overview.spotlight.noQuotaYet') }}</p>

    <footer class="bar">
      <UiButton kind="primary" :icon="primaryMeta.icon" @click="runPrimary">{{ primaryMeta.label }}</UiButton>
      <UiButton v-if="editable" icon="refresh" :loading="refreshing" @click="refreshOne">{{ t('accounts.refresh') }}</UiButton>
      <UiButton v-if="editable" icon="globe" @click="accountActions.setProxy([account])">{{ t('overview.spotlight.assignProxy') }}</UiButton>
      <UiButton v-if="rights.uses.value" icon="plus" @click="signIn.open({ kind: 'add' })">{{ t('overview.spotlight.addAnother') }}</UiButton>
    </footer>
  </section>
</template>

<style scoped>
.spotlight {
  display: grid;
  gap: 16px;
  margin-top: 14px;
  padding: 20px 22px;
  border: 1px solid var(--tp-border);
  border-radius: var(--tp-radius-card);
  background: var(--tp-surface);
}

.head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 14px;
}

.identity {
  display: grid;
  flex: 1;
  min-width: 200px;
  gap: 4px;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.name {
  font-size: 17px;
  font-weight: 640;
}

.tag {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  font-size: 11.5px;
  font-weight: 500;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.head-links {
  display: flex;
  align-items: center;
  gap: 12px;
}

.detail-link {
  text-decoration: none;
}

.detail-link:hover {
  color: var(--tp-text);
}

.cooldown {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 14px;
  border-radius: var(--tp-radius-m);
  background: var(--tp-soft);
}

.windows {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 12px;
}

.window-box,
.api-box {
  display: grid;
  gap: 8px;
  padding: 14px 16px;
  border-radius: var(--tp-radius-m);
  background: var(--tp-soft);
}

.window-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.pct {
  font-size: 24px;
  font-weight: 640;
  letter-spacing: -0.025em;
}

.pct small {
  margin-left: 2px;
  color: var(--tp-text-muted);
  font-size: 14px;
  font-weight: 500;
}

.window-foot {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  font-size: 12px;
}

.empty-quota {
  margin: 0;
  padding: 12px 14px;
  border-radius: var(--tp-radius-m);
  background: var(--tp-soft);
}

.bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
</style>
