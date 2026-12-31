<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { useAccounts } from '@/features/accounts/api'
import { useAccountActions } from '@/features/accounts/useAccountActions'
import { useLaunch } from '@/features/instances/useLaunch'
import TraceMiniList from '@/features/logs/components/TraceMiniList.vue'
import { t } from '@/shared/i18n/text'
import { parsePinned, togglePinned } from '@/shared/lib/pinned'
import { sinceText } from '@/shared/lib/time'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import IconButton from '@/shared/ui/IconButton.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { Pool } from '../api'
import { usePoolActions } from '../usePoolActions'
import MemberList from './MemberList.vue'
import MembersSheet from './MembersSheet.vue'
import PoolHistory from './PoolHistory.vue'
import PoolRules from './PoolRules.vue'
import PoolShares from './PoolShares.vue'
import PoolSummary from './PoolSummary.vue'
import StrategyPicker from './StrategyPicker.vue'

/** Everything about one pool: what it has, who is in it, and how it chooses. */
const props = defineProps<{ pool: Pool; now: Date }>()
const { allowed, workspaceId } = useWorkspace()
const preferences = usePreferences()
const canEdit = computed(() => allowed('pools.manage'))
const isPoolPinned = computed(() => parsePinned(preferences.pinnedPools).has(props.pool.id))
function togglePoolPin() {
  preferences.pinnedPools = togglePinned(preferences.pinnedPools, props.pool.id)
}
const router = useRouter()
const accounts = useAccounts()
const accountActions = useAccountActions()
const actions = usePoolActions()
const { launchPool } = useLaunch()

const menu = computed<MenuAction[]>(() => [
  { key: 'pin', icon: 'pin', label: t(isPoolPinned.value ? 'pools.unpinPool' : 'pools.pinPool'), run: togglePoolPin },
  ...(canEdit.value
    ? [
        { key: 'rename', icon: 'edit', label: t('common.rename'), run: () => void actions.rename(props.pool) },
        { key: 'remove', icon: 'trash', label: t('pools.dissolve'), run: () => void actions.remove(props.pool) },
      ]
    : []),
])

const adding = ref(false)
const strategy = computed({ get: () => props.pool.strategy, set: (value) => void actions.change(props.pool, { strategy: value }) })

const members = computed(() => props.pool.members.flatMap((m) => accounts.byId.value.get(m.account_id) ?? []))
const coolingMembers = computed(() => {
  const nowMs = props.now.getTime()
  return members.value.filter(
    (a) => (a.cooldown_until && new Date(a.cooldown_until).getTime() > nowMs) || (a.resting_models?.length ?? 0) > 0,
  )
})
/** When the oldest of the numbers above was read. */
const readAt = computed(() => {
  const times = members.value.flatMap((a) => a.quota?.observed_at ?? []).sort()
  return times[0] ? t('pools.updated', { when: sinceText(times[0], props.now) }) : ''
})
const refreshing = ref(false)
const waking = ref(false)
async function refresh() {
  refreshing.value = true
  await accountActions.refresh(members.value)
  refreshing.value = false
}
async function wakeCooling() {
  if (!coolingMembers.value.length) return
  waking.value = true
  await accountActions.wake(coolingMembers.value)
  waking.value = false
}
</script>

<template>
  <div class="details tp-scroll">
    <header>
      <h2 class="tp-ellipsis">{{ pool.name }}</h2>
      <ActionMenu :actions="menu" :label="t('accounts.moreFor', { name: pool.name })" />
      <UiButton
        v-if="pool.use === 'gateway' && router.hasRoute('gateway')"
        icon="gate"
        @click="router.push({ name: 'gateway', params: { workspaceId } })"
      >
        {{ t('pools.toGateway') }}
      </UiButton>
      <UiButton v-else-if="pool.use === 'launch' && allowed('instances.use')" kind="primary" icon="play" @click="launchPool(pool)">{{ t('pools.start') }}</UiButton>
    </header>
    <PoolSummary :pool="pool" :now="now" :editable="canEdit" @unpin="actions.pin(pool, null, '')" />

    <DrawerSection :title="t('pools.members')" class="members">
      <template #action>
        <span class="tp-sub">{{ readAt }}</span>
        <UiButton v-if="canEdit && coolingMembers.length" kind="link" icon="play" :loading="waking" @click="wakeCooling">
          {{ t('pools.wakeCooling', { count: coolingMembers.length }) }}
        </UiButton>
        <IconButton v-if="members.length" icon="refresh" :size="16" :label="t('accounts.refresh')" :loading="refreshing" @click="refresh" />
        <UiButton v-if="canEdit" kind="link" icon="plus" @click="adding = true">{{ t('pools.addMember') }}</UiButton>
      </template>
      <MemberList v-if="pool.members.length" :pool="pool" :now="now" :editable="canEdit" />
      <p v-else class="tp-sub">{{ t('pools.noMembers') }}</p>
    </DrawerSection>

    <DrawerSection :title="t('pools.strategy')"><StrategyPicker v-model="strategy" :disabled="!canEdit" /></DrawerSection>
    <DrawerSection :title="t('pools.rules.title')"><PoolRules :pool="pool" :editable="canEdit" /></DrawerSection>
    <PoolShares :pool="pool" />
    <DrawerSection :title="t('pools.history')"><PoolHistory :pool="pool" :now="now" :editable="canEdit" /></DrawerSection>
    <TraceMiniList :ref-id="pool.id" area="pool" :now="now" />
    <MembersSheet v-model:open="adding" :pool="pool" />
  </div>
</template>

<style scoped>
.details {
  min-width: 0;
  padding-right: 6px;
}

header {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 38px;
}

h2 {
  flex: 1;
  font-size: 19px;
  font-weight: 640;
}

.members {
  margin-top: 22px;
}
</style>
