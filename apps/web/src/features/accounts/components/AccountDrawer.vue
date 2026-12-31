<script setup lang="ts">
import { computed } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { vendorPanels } from '@/providers/registry'
import TraceMiniList from '@/features/logs/components/TraceMiniList.vue'
import { t } from '@/shared/i18n/text'
import { useLast } from '@/shared/lib/useLast'
import Drawer from '@/shared/ui/Drawer.vue'
import StatusDot from '@/shared/ui/StatusDot.vue'
import Tile from '@/shared/ui/Tile.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useAccounts } from '../api'
import { useKeyTest } from '../keyTest'
import { useSignInFlow } from '../signInFlow'
import { accountState, stateText, type StateContext } from '../state'
import { useAccountActions } from '../useAccountActions'
import { useAccountRights } from '../useAccountRights'
import { isAdded, useVendors } from '../vendors'
import BelongsSection from './drawer/BelongsSection.vue'
import DetailsSection from './drawer/DetailsSection.vue'
import EnvironmentSection from './drawer/EnvironmentSection.vue'
import OtpSection from './drawer/OtpSection.vue'
import QuotaSection from './drawer/QuotaSection.vue'
import ShareSection from './drawer/ShareSection.vue'
import UsesSection from './drawer/UsesSection.vue'
import UsageBars from './UsageBars.vue'

/** Everything about one account. The sections that do not apply to it are not there. */
const props = defineProps<{ context: StateContext }>()
const id = defineModel<string | null>('id', { required: true })

const rights = useAccountRights()
const accounts = useAccounts()
const { vendorIcon, vendorLabel, providerById } = useVendors()
const actions = useAccountActions()
const signIn = useSignInFlow()
const keyTest = useKeyTest()
const { allowed } = useWorkspace()

const current = computed(() => (id.value ? accounts.byId.value.get(id.value) : undefined))
const open = computed({ get: () => !!current.value, set: (is) => is || (id.value = null) })
/** Stays on the page while the drawer leaves. */
const account = useLast(() => current.value)

/** Of one's own sign-ins everything; of the workspace's keys only for who looks after them. */
const editable = computed(() => !!account.value && rights.mayChange(account.value))
const state = computed(() => account.value && accountState(account.value, props.context))
const provider = computed(() => account.value && providerById.value.get(account.value.provider))
const works = computed(() => account.value?.logins.some((l) => l.use !== 'chat') ?? false)
const panels = computed(() => (provider.value ? vendorPanels(provider.value.id, provider.value.panels ?? []) : []))

function signInAgain() {
  if (account.value) signIn.open({ kind: 'login', account: account.value, use: provider.value?.use ?? 'work' })
}

function test() {
  if (account.value) keyTest.open({ kind: 'account', accountId: account.value.id, name: account.value.name })
}

function remove() {
  if (!account.value) return
  actions.remove([account.value])
  id.value = null
}
</script>

<template>
  <Drawer v-model:open="open" :title="account?.name ?? ''">
    <template #icon><Tile v-if="account" :icon="vendorIcon(account.vendor_id)" /></template>
    <template #subtitle>
      <template v-if="account && state"><StatusDot :tone="state.tone" />{{ vendorLabel(account.vendor_id) }} · {{ stateText(state, account) }}</template>
    </template>
    <template #actions>
      <UiButton v-if="editable && account?.status === 'needs_login'" kind="primary" icon="key" @click="signInAgain">
        {{ t('accounts.signInAgain') }}
      </UiButton>
      <UiButton v-if="account?.kind === 'api' && allowed('gateway.manage')" icon="radar" @click="test">{{ t('accounts.test.start') }}</UiButton>
    </template>
    <template v-if="account">
      <QuotaSection :account="account" :context="context" :editable="editable" />
      <UsageBars :account-id="account.id" />
      <UsesSection :account="account" :editable="editable" />
      <component :is="panel" v-for="(panel, i) in panels" :key="i" :account="account" />
      <BelongsSection v-if="works" :account="account" :editable="rights.mayPool.value" />
      <EnvironmentSection v-if="account.kind !== 'api'" :account="account" :now="context.now" :editable="editable" />
      <OtpSection v-if="account.kind !== 'api'" :account="account" :editable="editable" />
      <ShareSection v-if="account.kind === 'tool' && !isAdded(account.provider)" :account="account" :editable="editable" />
      <DetailsSection :account="account" :now="context.now" :editable="editable" />
      <TraceMiniList :ref-id="account.id" area="account" :now="context.now" />
      <div v-if="editable" class="foot">
        <UiButton v-if="rights.manages.value && works && account.kind === 'tool' && !account.is_default" icon="star" @click="actions.makeDefault(account)">
          {{ t('accounts.action.makeDefault') }}
        </UiButton>
        <UiButton :icon="account.status === 'paused' ? 'play' : 'pause'" @click="actions.togglePaused(account)">
          {{ t(account.status === 'paused' ? 'accounts.action.resume' : 'accounts.action.pause') }}
        </UiButton>
        <UiButton icon="trash" @click="remove">{{ t('accounts.action.remove') }}</UiButton>
      </div>
    </template>
  </Drawer>
</template>

<style scoped>
.foot {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
