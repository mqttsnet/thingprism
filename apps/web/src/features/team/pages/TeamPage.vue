<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { TeamMember } from '../api'
import InvitationList from '../components/InvitationList.vue'
import InviteSheet from '../components/InviteSheet.vue'
import MemberDrawer from '../components/MemberDrawer.vue'
import MemberTable from '../components/MemberTable.vue'
import MyTeam from '../components/MyTeam.vue'
import RemoveSheet from '../components/RemoveSheet.vue'
import SettingsTab from '../components/SettingsTab.vue'
import SharesTab from '../components/SharesTab.vue'
import UsageTab from '../components/UsageTab.vue'

/**
 * 团队. Administrators set it up once: who is in it, what they may use and how much. Everybody else sees
 * what they were given.
 */
type Tab = 'members' | 'usage' | 'shares' | 'settings'
const TABS: readonly Tab[] = ['members', 'usage', 'shares', 'settings']

const { isAdmin, workspace } = useWorkspace()
const query = useQueryParam<Tab>('tab')
const tab = computed<Tab | null>({
  get: () => (query.value && TABS.includes(query.value) ? query.value : 'members'),
  set: (next) => (query.value = next === 'members' ? null : next),
})
const current = useQueryParam('id')

const inviting = ref(false)
const removing = ref<TeamMember | null>(null)
function askToRemove(member: TeamMember) {
  removing.value = member
  current.value = null
}
</script>

<template>
  <PageHead :title="t('nav.team')" :description="workspace?.name">
    <template v-if="isAdmin">
      <Segmented v-model="tab" :label="t('team.tabs')" :options="TABS.map((value) => ({ value, label: t(`team.tab.${value}`) }))" />
      <UiButton kind="primary" icon="plus" data-testid="invite-member" @click="inviting = true">{{ t('team.invite') }}</UiButton>
    </template>
  </PageHead>
  <div v-if="!isAdmin" class="tp-scroll"><MyTeam :team="workspace?.name ?? ''" /></div>
  <template v-else>
    <div :key="tab ?? ''" class="tp-scroll tp-table-box">
      <template v-if="tab === 'members'">
        <MemberTable :current="current" @open="current = current === $event ? null : $event" />
        <InvitationList />
      </template>
      <UsageTab v-else-if="tab === 'usage'" />
      <SharesTab v-else-if="tab === 'shares'" />
      <SettingsTab v-else />
    </div>
    <MemberDrawer v-model:id="current" @remove="askToRemove" />
    <InviteSheet v-model:open="inviting" />
    <RemoveSheet v-model:member="removing" />
  </template>
</template>
