<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { usePreferences } from '@/app/preferences'
import { useAccountApi, useAccounts } from '@/features/accounts/api'
import { useSignInFlow } from '@/features/accounts/signInFlow'
import { usable } from '@/features/accounts/state'
import { useAccountContext } from '@/features/accounts/useAccountContext'
import { useVendors } from '@/features/accounts/vendors'
import { useInstances } from '@/features/instances/api'
import { isLive } from '@/features/instances/state'
import { useLaunch } from '@/features/instances/useLaunch'
import { usePools } from '@/features/pools/api'
import { useUsage, type Days } from '@/features/usage/api'
import { attempt } from '@/shared/api/attempt'
import { useWorkspaceId } from '@/shared/api/workspace'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import StatLink from '@/shared/ui/StatLink.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { accountBands, poolBands, type Band } from '../bands'
import AttentionList from '../components/AttentionList.vue'
import SpectrumPanel from '../components/SpectrumPanel.vue'

/** What all accounts have left, and what waits for the user. */
const router = useRouter()
const workspaceId = useWorkspaceId()
const preferences = usePreferences()
const accounts = useAccounts()
const pools = usePools()
const instances = useInstances()
const usage = useUsage(ref<Days>(1))
const { context, now, proxies } = useAccountContext()
const { providerById } = useVendors()
const api = useAccountApi()
const signIn = useSignInFlow()
const { launchAccount, launchPool } = useLaunch()

const list = computed(() => accounts.data.value ?? [])
const bands = computed(() =>
  preferences.overviewBy === 'pool' ? poolBands(pools.data.value ?? [], list.value, context.value) : accountBands(list.value, context.value),
)
const page = (name: string) => ({ name, params: { workspaceId: workspaceId.value } })
/** A number leads somewhere only if this workspace has that page. */
const link = (name: string) => (router.hasRoute(name) ? page(name) : undefined)
const stats = computed(() => [
  { label: t('overview.accounts'), value: list.value.length, to: link('accounts') },
  { label: t('overview.available'), value: list.value.filter((a) => usable(a, context.value)).length, to: link('accounts') },
  { label: t('overview.running'), value: instances.data.value?.filter(isLive).length, to: link('instances') },
  { label: t('overview.tokensToday'), value: usage.data.value && formatTokens(usage.data.value.total.total), to: link('usage') },
])

const refreshing = ref(false)
const pulse = ref(0)

async function refresh() {
  refreshing.value = true
  pulse.value += 1
  await attempt(api.batch({ ids: list.value.map((a) => a.id), action: 'refresh' }), t('common.failed'))
  refreshing.value = false
}

function open(band: Band) {
  if (band.kind === 'pool') void router.push({ ...page('pools'), query: { id: band.pool.id } })
  else void router.push({ ...page('accounts'), query: { id: band.account.id } })
}

function act(band: Band) {
  if (band.kind === 'pool') return launchPool(band.pool)
  const { account, state } = band
  if (state.code === 'needs_login') {
    return signIn.open({ kind: 'login', account, use: providerById.value.get(account.provider)?.use ?? 'work' })
  }
  if (state.code === 'proxy_down' || state.code === 'exit_changed') {
    return router.push({ ...page('proxies'), query: { id: account.proxy_id! } })
  }
  return launchAccount(account)
}
</script>

<template>
  <PageHead :title="t('overview.title')">
    <span v-if="list.length" class="tp-sub">
      {{ refreshing ? t('overview.refreshing') : t('overview.updated', { when: sinceText(new Date(accounts.dataUpdatedAt.value), now) }) }}
    </span>
    <IconButton v-if="list.length" icon="refresh" :label="t('overview.refreshAll')" :loading="refreshing" @click="refresh" />
  </PageHead>
  <AsyncState :query="accounts" :what="t('nav.accounts')">
    <EmptyState v-if="list.length === 0" icon="users" :title="t('overview.emptyTitle')" :description="t('overview.emptyHint')">
      <UiButton kind="primary" icon="plus" @click="signIn.open({ kind: 'add' })">{{ t('overview.addAccount') }}</UiButton>
    </EmptyState>
    <div v-else class="tp-scroll page">
      <div class="stats">
        <StatLink v-for="stat in stats" :key="stat.label" :value="stat.value" :label="stat.label" :to="stat.to" />
        <span class="tp-spacer" />
        <Segmented
          v-model="preferences.overviewBy"
          :label="t('overview.by')"
          :options="[
            { value: 'pool', label: t('overview.byPool') },
            { value: 'account', label: t('overview.byAccount') },
          ]"
        />
      </div>
      <SpectrumPanel :key="preferences.overviewBy" :bands="bands" :pulse="pulse" @open="open" @act="act" />
      <AttentionList :accounts="list" :proxies="proxies.data.value ?? []" :now="now" />
    </div>
  </AsyncState>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
}

.stats {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 34px;
  margin: 14px 0 4px;
}

@media (max-width: 760px) {
  .stats {
    gap: 12px 24px;
  }
}
</style>
