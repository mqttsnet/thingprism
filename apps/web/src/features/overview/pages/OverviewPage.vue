<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useLook } from '@/app/look'
import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useAccountApi, useAccounts, type Account } from '@/features/accounts/api'
import ClientAuthSwitchSheet from '@/features/accounts/components/ClientAuthSwitchSheet.vue'
import ImportSheet from '@/features/accounts/components/ImportSheet.vue'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { usable } from '@/features/accounts/state'
import { useAccountContext } from '@/features/accounts/useAccountContext'
import { useAccountRights } from '@/features/accounts/useAccountRights'
import { useVendors } from '@/features/accounts/vendors'
import { useLaunch } from '@/features/instances/useLaunch'
import { useWindowForm } from '@/features/instances/windowForm'
import { usePools } from '@/features/pools/api'
import { isProblem } from '@/features/proxies/state'
import { useUsage, type Days } from '@/features/usage/api'
import { attempt } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { rem } from '@/shared/lib/rem'
import { sinceText } from '@/shared/lib/time'
import { useBox } from '@/shared/lib/useBox'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Icon from '@/shared/ui/Icon.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { minuteOf, nowOf, shownSources, todayOf } from '../activity'
import DashboardCustomizeSheet from '../components/DashboardCustomizeSheet.vue'
import FlowPanel from '../components/FlowPanel.vue'
import KeyNumbers from '../components/KeyNumbers.vue'
import OverviewEmpty from '../components/OverviewEmpty.vue'
import QuickChatBar from '../components/QuickChatBar.vue'
import TodayPanel from '../components/TodayPanel.vue'
import { accountRows, MOST_ROWS, poolRows, type Row } from '../rows'
import { ACCOUNT_ROW, fit, SOURCE_ROW, wished } from '../room'
import { overviewMode } from '../starter'
import { comparison } from '../statistics'
import { useActivity } from '../useActivity'
import { useMinute } from '../useMinute'

/** 总览: ThingPrism prototype layout — typographic KPIs, live Glass Prism light flow, and 3-column Today summary. */
const MOST_SOURCES = 6
/** Below this width there is no picture, only two lists that take the height they need. */
const NARROW = 43 * 16
const NOTHING = nowOf({ sources: [], minute: [], today: { tokens: 0, requests: 0 } }, 0)

const router = useRouter()
const workspaceId = useWorkspaceId()
const { has } = useWorkspace()
const look = useLook()
const preferences = usePreferences()
const accounts = useAccounts()
const pools = usePools()
const usage = useUsage(ref<Days>(1))
const { context, now: clock, proxies } = useAccountContext()
const { providerById, vendorById } = useVendors()
const rights = useAccountRights()
const api = useAccountApi()
const signIn = useSignInFlow()
const windowForm = useWindowForm()
const { launchAccount, launchPool } = useLaunch()

const panel = ref<InstanceType<typeof FlowPanel> | null>(null)
// After the lists have changed: the light needs the row it goes to.
const activity = useActivity((event) => void nextTick(() => panel.value?.hear(event)))
const { at, samples } = useMinute(activity.now)
const now = computed(() => activity.now.value ?? NOTHING)
const today = computed(() => todayOf(now.value))
/** Heard of since the usage was asked for, which the hour that runs does not have yet. */
const extra = computed(() => now.value.answers.filter((a) => a.at > usage.dataUpdatedAt.value).reduce((sum, a) => sum + a.tokens, 0))

const list = computed(() => accounts.data.value ?? [])
const on = computed(() => list.value.filter((a) => a.status !== 'paused'))
const importing = ref(false)
const customizing = ref(false)
const demoActive = ref(false)
const switchingClientProviderId = ref<string | null>(null)
const switchingClientProvider = computed(() =>
  switchingClientProviderId.value ? (providerById.value.get(switchingClientProviderId.value) ?? null) : null,
)
const switchSheetOpen = computed({
  get: () => switchingClientProvider.value !== null,
  set: (open) => {
    if (!open) switchingClientProviderId.value = null
  },
})

const coolingCount = computed(() => {
  const nowMs = clock.value.getTime()
  return on.value.filter(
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
const proxiesBad = computed(() => proxyList.value.filter(isProblem).length)
const proxiesOk = computed(() => proxyList.value.length - proxiesBad.value)

const mode = computed(() => overviewMode({ totalAccounts: list.value.length }))

const sheet = ref<HTMLElement | null>(null)
const pageBox = useBox(() => sheet.value)
const flowBox = useBox(() => panel.value?.$el as HTMLElement | undefined)
const room = computed(() => ((pageBox.value?.width ?? 0) >= NARROW ? flowBox.value?.height : undefined))

const sourceFit = computed(() => (room.value ? fit(now.value.sources.length, room.value, SOURCE_ROW) : { rows: MOST_SOURCES, height: SOURCE_ROW.least }))
const sources = computed(() => shownSources(now.value.sources, sourceFit.value.rows))
const rowsFor = (most: number): Row[] =>
  preferences.overviewBy === 'pool'
    ? poolRows(list.value, accounts.byId.value, pools.data.value ?? [], sources.value, context.value, most)
    : accountRows(list.value, pools.data.value ?? [], sources.value, context.value, most)
const everyRow = computed(() => rowsFor(Infinity).length)
const accountFit = computed(() => (room.value ? fit(everyRow.value, room.value, ACCOUNT_ROW) : { rows: MOST_ROWS, height: ACCOUNT_ROW.least }))
const rows = computed(() => rowsFor(accountFit.value.rows))
const sizes = computed(() => ({
  '--wished': rem(wished(everyRow.value, now.value.sources.length)),
  '--account-row': rem(accountFit.value.height),
  '--source-row': rem(sourceFit.value.height),
}))
/** Of today, with what was heard since the usage was asked for. */
const tokensOf = (account: Account) => {
  const known = (usage.data.value?.by_account ?? []).filter((row) => account.logins.some((l) => l.account_id === row.id))
  const since = now.value.answers.filter((a) => a.at > usage.dataUpdatedAt.value && account.logins.some((l) => l.account_id === a.account))
  return usage.data.value && [...known.map((row) => row.total.total), ...since.map((a) => a.tokens)].reduce((sum, n) => sum + n, 0)
}
const hidden = computed(() => (preferences.overviewBy === 'account' ? on.value.length - rows.value.length : 0))
const page = (name: string, query?: Record<string, string>) => ({ name, params: { workspaceId: workspaceId.value }, query })

/** Smart CTA inside FlowPanel when nothing is running yet. */
const hasWorkAccount = computed(() =>
  on.value.some((a) => vendorById.value.get(a.vendor_id)?.work || a.logins.some((l) => l.use === 'work')),
)
const firstChatAccount = computed(() =>
  on.value.find((a) => vendorById.value.get(a.vendor_id)?.chat || a.logins.some((l) => l.use === 'chat')),
)
const canPreviewDemo = computed(() => !look.still && rows.value.length > 0 && (sources.value.length === 0 || demoActive.value))

const refreshing = ref(false)
async function refresh() {
  refreshing.value = true
  panel.value?.pulse()
  await attempt(api.batch({ ids: list.value.map((a) => a.id), action: 'refresh' }), t('common.failed'))
  refreshing.value = false
}

function toggleDemo() {
  if (demoActive.value) panel.value?.stopDemo()
  else panel.value?.startDemo()
}

function act(row: Row) {
  if (row.kind === 'pool') {
    if (row.pool.use === 'gateway' && !row.pool.provider && router.hasRoute('gateway')) {
      return router.push(page('gateway'))
    }
    return launchPool(row.pool)
  }
  const { account, state } = row
  if (state.code === 'needs_login') {
    return signIn.open({ kind: 'login', account, use: providerById.value.get(account.provider)?.use ?? 'work' })
  }
  if (row.stuck) return router.push(page('proxies', { id: account.proxy_id! }))
  const vendor = vendorById.value.get(account.vendor_id)
  if (!vendor?.work && (vendor?.chat || account.logins.some((l) => l.use === 'chat'))) {
    return router.push(page('chat', { id: account.id }))
  }
  return launchAccount(account)
}
</script>

<template>
  <PageHead :title="t('overview.title')">
    <span v-if="list.length" class="tp-sub">
      {{ refreshing ? t('overview.refreshing') : t('overview.updated', { when: sinceText(new Date(accounts.dataUpdatedAt.value), clock) }) }}
    </span>
    <IconButton v-if="list.length" icon="refresh" :label="t('overview.refreshAll')" :loading="refreshing" @click="refresh" />
    <IconButton v-if="list.length" icon="sliders" :label="t('overview.floating.customize')" @click="customizing = true" />
    <IconButton v-if="list.length && rights.manages.value" icon="radar" :label="t('overview.importOrScan')" @click="importing = true" />
    <UiButton v-if="list.length && rights.uses.value" icon="plus" @click="signIn.open({ kind: 'add' })">{{ t('overview.addAccount') }}</UiButton>
  </PageHead>
  <AsyncState :query="accounts" :what="t('nav.accounts')">
    <OverviewEmpty v-if="mode === 'empty'" @import="importing = true" />
    <div v-else ref="sheet" class="tp-scroll page" :style="sizes">
      <KeyNumbers
        :tokens="today.tokens"
        :requests="today.requests"
        :compared="comparison(today.tokens, usage.data.value?.before ?? null)"
        :minute="minuteOf(now, at)"
        :samples="samples"
        :usable="on.filter((a) => usable(a, context)).length"
        :accounts="on.length"
        :cooling="coolingCount"
        :pool-remaining="avgPoolRemaining"
        :pool-count="poolList.length"
        :proxies-ok="proxiesOk"
        :proxies-total="proxyList.length"
        :proxies-bad="proxiesBad"
      />
      <QuickChatBar
        :accounts="list"
        :proxies="proxies.byId.value"
        :context="context"
        @switch-client="switchingClientProviderId = $event"
      />

      <div class="heads tp-sub">
        <span>{{ demoActive ? t('overview.demo.using') : t('overview.using') }}</span>
        <div class="legend">
          <span class="legend-marks" aria-hidden="true">
            <i class="request" />{{ t('overview.request') }}
            <i class="answer" />{{ t('overview.answer') }}
          </span>
          <button
            v-if="canPreviewDemo"
            type="button"
            class="demo-pill"
            :class="{ active: demoActive }"
            :aria-pressed="demoActive"
            :title="t(demoActive ? 'overview.demo.stopHint' : 'overview.demo.playHint')"
            @click="toggleDemo"
          >
            <Icon :name="demoActive ? 'stop' : 'play'" :size="11" />
            <span>{{ t(demoActive ? 'overview.demo.stop' : 'overview.demo.play') }}</span>
          </button>
        </div>
        <Segmented
          v-model="preferences.overviewBy"
          class="by"
          :label="t('overview.by')"
          :options="[
            { value: 'account', label: t('overview.byAccount') },
            { value: 'pool', label: t('overview.byPool') },
          ]"
        />
      </div>

      <FlowPanel
        ref="panel"
        :now="now"
        :at="at"
        :sources="sources"
        :rows="rows"
        :proxies="proxies.byId.value"
        :context="context"
        :today="tokensOf"
        @act="act"
        @demo-change="demoActive = $event"
      >
        <template #nothing>
          <div class="nothing">
            <p class="tp-sub">{{ t(activity.isError.value ? 'overview.unknownNow' : 'overview.nobody') }}</p>
            <div class="nothing-actions">
              <UiButton v-if="hasWorkAccount" icon="plus" @click="windowForm.create()">{{ t('windows.create') }}</UiButton>
              <UiButton v-else-if="firstChatAccount && router.hasRoute('chat')" icon="chat" @click="router.push(page('chat', { id: firstChatAccount.id }))">
                {{ t('overview.quickStart.openChat') }}
              </UiButton>
              <UiButton v-else-if="has('gateway') && router.hasRoute('gateway')" icon="gate" @click="router.push(page('gateway'))">
                {{ t('overview.quickStart.openGateway') }}
              </UiButton>
              <UiButton v-if="canPreviewDemo && !demoActive" kind="link" @click="toggleDemo">
                {{ t('overview.demo.tryFlow') }}
              </UiButton>
            </div>
          </div>
        </template>
        <template #moreSources>
          <p v-if="now.sources.length > sources.length" class="more left">
            <RouterLink :to="page('instances')" class="tp-sub">{{ t('overview.moreSources', { count: now.sources.length - sources.length }) }}</RouterLink>
          </p>
        </template>
        <template #more>
          <li v-if="hidden > 0" class="more">
            <RouterLink :to="page('accounts')" class="tp-sub">{{ t('overview.moreAccounts', { count: hidden }) }}</RouterLink>
          </li>
        </template>
      </FlowPanel>

      <TodayPanel :usage="usage.data.value" :extra="extra" :accounts="on" :now="clock" />
    </div>
  </AsyncState>
  <ImportSheet v-model:open="importing" />
  <DashboardCustomizeSheet v-model:open="customizing" />
  <ClientAuthSwitchSheet v-model:open="switchSheetOpen" :provider="switchingClientProvider" />
</template>

<style scoped>
.page {
  --flow-columns: 200px minmax(0, 1fr) minmax(330px, 43%);

  display: flex;
  flex-direction: column;
}

.heads {
  display: grid;
  flex: none;
  grid-template-columns: var(--flow-columns);
  align-items: center;
  margin-top: 12px;
}

.by {
  justify-self: end;
}

.legend {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}

.legend-marks {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.legend i {
  height: 3px;
}

.request {
  width: 22px;
  border-radius: 2px;
  background: linear-gradient(90deg, transparent, var(--tp-text-muted));
}

.answer {
  width: 20px;
  margin-left: 12px;
  background: radial-gradient(circle, var(--tp-text-muted) 1.4px, transparent 1.7px) 0 50% / 6px 3px;
}

.demo-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 22px;
  margin-left: 12px;
  padding: 0 8px;
  border-radius: 999px;
  background: var(--tp-soft);
  color: var(--tp-text-muted);
  font-size: 11.5px;
  cursor: pointer;
  transition:
    background-color 0.14s,
    color 0.14s;
}

.demo-pill:hover {
  background: var(--tp-soft-strong);
  color: var(--tp-text);
}

.demo-pill.active {
  background: color-mix(in srgb, var(--tp-secondary) 16%, transparent);
  color: var(--tp-text);
}

.nothing {
  display: grid;
  gap: 10px;
  justify-items: start;
}

.nothing-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}

.more {
  height: 26px;
  margin-left: 31px;
}

.more.left {
  margin-left: 42px;
}

.more a {
  display: inline-block;
  padding: 4px 0;
  text-decoration: none;
}

.more a:hover {
  color: var(--tp-text);
}

@container page (max-width: 68rem) {
  .page {
    --flow-columns: 176px minmax(0, 1fr) minmax(262px, 45%);
  }
}

@container page (max-width: 43rem) {
  .heads {
    grid-template-columns: 1fr auto;
  }

  .legend {
    display: none;
  }
}

@media (max-width: 760px) {
  .heads {
    grid-template-columns: 1fr auto;
  }

  .legend {
    display: none;
  }
}
</style>
