<script setup lang="ts">
import { computed, ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import IconButton from '@/shared/ui/IconButton.vue'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import type { CustomRole, TeamGroup, TeamMember } from '../api'
import GroupsTab from '../components/GroupsTab.vue'
import InvitationList from '../components/InvitationList.vue'
import InviteSheet from '../components/InviteSheet.vue'
import MemberDrawer from '../components/MemberDrawer.vue'
import MemberTable from '../components/MemberTable.vue'
import MyTeam from '../components/MyTeam.vue'
import RemoveSheet from '../components/RemoveSheet.vue'
import RolesTab from '../components/RolesTab.vue'
import SettingsTab from '../components/SettingsTab.vue'
import SharesTab from '../components/SharesTab.vue'
import UsageTab from '../components/UsageTab.vue'

/**
 * 团队. Administrators set it up once: who is in it, what they may use and how much. Everybody else sees
 * what they were given.
 */
type Tab = 'members' | 'groups' | 'usage' | 'shares' | 'roles' | 'settings'
const TABS: readonly Tab[] = ['members', 'groups', 'usage', 'shares', 'roles', 'settings']

const { isAdmin, role, workspace } = useWorkspace()
const query = useQueryParam<Tab>('tab')
const tab = computed<Tab | null>({
  get: () => (query.value && TABS.includes(query.value) ? query.value : 'members'),
  set: (next) => (query.value = next === 'members' ? null : next),
})
const current = useQueryParam('id')

/** What a member sees of the team, for whoever sets it up. */
const asMember = ref(false)
const inviting = ref(false)
const removing = ref<TeamMember | null>(null)
const group = ref<TeamGroup | 'new' | null>(null)
const customRole = ref<CustomRole | 'new' | null>(null)
function askToRemove(member: TeamMember) {
  removing.value = member
  current.value = null
}
</script>

<template>
  <PageHead :title="t('nav.team')" :description="workspace?.name">
    <template v-if="isAdmin">
      <IconButton icon="eye" :label="t('team.asMember')" :pressed="asMember" @click="asMember = !asMember" />
      <Segmented v-if="!asMember" v-model="tab" :label="t('team.tabs')" :options="TABS.map((value) => ({ value, label: t(`team.tab.${value}`) }))" />
      <template v-if="!asMember">
        <UiButton v-if="tab === 'groups'" kind="primary" icon="plus" @click="group = 'new'">{{ t('team.group.add') }}</UiButton>
        <UiButton v-else-if="tab === 'roles' && role === 'owner'" kind="primary" icon="plus" @click="customRole = 'new'">{{ t('team.customRole.add') }}</UiButton>
        <UiButton v-else-if="tab === 'members'" kind="primary" icon="plus" data-testid="invite-member" @click="inviting = true">{{ t('team.invite') }}</UiButton>
      </template>
    </template>
  </PageHead>
  <div v-if="!isAdmin || asMember" class="tp-scroll"><MyTeam :team="workspace?.name ?? ''" :preview="asMember" /></div>
  <template v-else>
    <div :key="tab ?? ''" class="tp-scroll tp-table-box">
      <template v-if="tab === 'members'">
        <MemberTable :current="current" @open="current = current === $event ? null : $event" />
        <InvitationList />
      </template>
      <GroupsTab v-else-if="tab === 'groups'" v-model:editing="group" />
      <UsageTab v-else-if="tab === 'usage'" />
      <SharesTab v-else-if="tab === 'shares'" />
      <RolesTab v-else-if="tab === 'roles'" v-model:editing="customRole" />
      <SettingsTab v-else />
    </div>
    <MemberDrawer v-model:id="current" @remove="askToRemove" />
    <InviteSheet v-model:open="inviting" />
    <RemoveSheet v-model:member="removing" />
  </template>
</template>
