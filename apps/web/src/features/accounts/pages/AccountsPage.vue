<script setup lang="ts">
import { computed, ref } from 'vue'

import { usePreferences } from '@/app/preferences'
import { t } from '@/shared/i18n/text'
import { download } from '@/shared/lib/download'
import { parsePinned, pinnedFirst } from '@/shared/lib/pinned'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import AsyncState from '@/shared/ui/AsyncState.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import { FEW } from '@/shared/ui/listView'
import PageHead from '@/shared/ui/PageHead.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccountApi, useAccounts } from '../api'
import AccountCards from '../components/AccountCards.vue'
import AccountDrawer from '../components/AccountDrawer.vue'
import AccountFilters from '../components/AccountFilters.vue'
import AccountMenu from '../components/AccountMenu.vue'
import AccountTable from '../components/AccountTable.vue'
import BatchBar from '../components/BatchBar.vue'
import HealthCheckSheet from '../components/HealthCheckSheet.vue'
import ImportSheet from '../components/ImportSheet.vue'
import { matchesFilter, NO_FILTER, sortAccounts, type AccountFilter } from '../filters'
import { diagnoseAccounts } from '../health'
import { useSignInFlow } from '../signInFlow'
import { useAccountActions } from '../useAccountActions'
import { useAccountContext } from '../useAccountContext'
import { useAccountRights } from '../useAccountRights'
import { useVendors } from '../vendors'

/** Every account at every vendor: find it, see what it has left, use it, and look after it. */
const preferences = usePreferences()
const { manages, uses } = useAccountRights()
const accounts = useAccounts()
const api = useAccountApi()
const { context } = useAccountContext()
const { vendorLabel, providerName } = useVendors()
const actions = useAccountActions()
const signIn = useSignInFlow()

/** 总览 leads to those that need somebody. */
const show = useQueryParam<'attention'>('show')
const filter = ref<AccountFilter>({ ...NO_FILTER, status: show.value === 'attention' ? 'attention' : '' })
show.value = null
const selected = ref<ReadonlySet<string>>(new Set())
const current = useQueryParam('id')
const importing = ref(false)
const checkingHealth = ref(false)

const list = computed(() => accounts.data.value ?? [])
const pinnedSet = computed(() => parsePinned(preferences.pinnedAccounts))
const health = computed(() => diagnoseAccounts(list.value, context.value))
const shown = computed(() =>
  pinnedFirst(
    sortAccounts(
      list.value.filter((a) =>
        matchesFilter(a, filter.value, context.value, [vendorLabel(a.vendor_id), ...a.logins.map((l) => providerName(l.provider))]),
      ),
      preferences.accountsSort,
      context.value,
    ),
    pinnedSet.value,
  ),
)
/** Only what is still there and on the page: a hidden row must not be changed unseen. */
const chosen = computed(() => shown.value.filter((a) => selected.value.has(a.id)))

const refreshing = ref(false)
async function refresh() {
  refreshing.value = true
  await actions.refresh(list.value)
  refreshing.value = false
}

const more = computed<MenuAction[]>(() => [
  {
    key: 'health',
    icon: 'warn',
    label: health.value.findings.length ? t('accounts.healthIssues', { count: health.value.findings.length }) : t('accounts.healthCheck'),
    run: () => (checkingHealth.value = true),
  },
  ...(manages.value ? [{ key: 'export', icon: 'up2', label: t('accounts.export'), run: () => download(api.exportUrl()) }] : []),
])

const toggle = (id: string) => (current.value = current.value === id ? null : id)
</script>

<template>
  <PageHead :title="t('accounts.title')" :count="accounts.data.value?.length">
    <IconButton
      :icon="preferences.hideEmails ? 'eyeoff' : 'eye'"
      :label="t(preferences.hideEmails ? 'accounts.showEmails' : 'accounts.hideEmails')"
      :pressed="preferences.hideEmails"
      @click="preferences.hideEmails = !preferences.hideEmails"
    />
    <IconButton v-if="uses && list.length" icon="refresh" :label="t('accounts.refresh')" :loading="refreshing" @click="refresh" />
    <AccountMenu v-if="list.length" v-model="filter" :accounts="list" :context="context" />
    <ActionMenu v-if="list.length" :actions="more" />
    <UiButton v-if="manages" icon="down2" @click="importing = true">{{ t('accounts.import') }}</UiButton>
    <UiButton v-if="uses" kind="primary" icon="plus" @click="signIn.open({ kind: 'add' })">{{ t('accounts.add') }}</UiButton>
  </PageHead>

  <AsyncState :query="accounts" :what="t('nav.accounts')">
    <EmptyState v-if="list.length === 0" icon="users" :title="t('accounts.emptyTitle')" :description="t(manages ? 'accounts.emptyHint' : 'accounts.emptyOwn')">
      <div class="empty-actions">
        <UiButton v-if="uses" kind="primary" icon="plus" @click="signIn.open({ kind: 'add' })">{{ t('accounts.add') }}</UiButton>
        <UiButton v-if="manages" icon="radar" @click="importing = true">{{ t('accounts.importing.scan') }}</UiButton>
      </div>
    </EmptyState>
    <template v-else>
      <AccountFilters v-if="list.length > FEW || filter.status === 'attention'" v-model="filter" :accounts="list" :context="context" />
      <EmptyState v-if="shown.length === 0" :title="t('accounts.noMatch')">
        <UiButton kind="link" @click="filter = { ...NO_FILTER }">{{ t('accounts.clearFilters') }}</UiButton>
      </EmptyState>
      <div v-else-if="preferences.accountsView === 'cards'" class="tp-scroll">
        <AccountCards v-model:selected="selected" :accounts="shown" :context="context" :current="current" @open="toggle" />
      </div>
      <div v-else class="tp-scroll tp-table-box list">
        <AccountTable
          v-model:selected="selected"
          :accounts="shown"
          :context="context"
          :current="current"
          @open="toggle"
        />
      </div>
      <BatchBar v-if="chosen.length" :accounts="chosen" :total="shown.length" @all="selected = new Set(shown.map((a) => a.id))" @clear="selected = new Set()" />
    </template>
  </AsyncState>

  <AccountDrawer v-model:id="current" :context="context" />
  <HealthCheckSheet v-model:open="checkingHealth" :accounts="list" :context="context" @open-account="(id) => (current = id)" />
  <ImportSheet v-model:open="importing" />
</template>

<style scoped>
.list {
  margin: 0 -10px;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}
</style>
