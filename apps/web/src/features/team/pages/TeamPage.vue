<script setup lang="ts">
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { platformAtLeast } from '@/app/navigation'
import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import { useQueryParam } from '@/shared/lib/useQueryParam'
import PageHead from '@/shared/ui/PageHead.vue'
import Segmented from '@/shared/ui/Segmented.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import InvitationList from '../components/InvitationList.vue'
import InviteSheet from '../components/InviteSheet.vue'
import MemberTable from '../components/MemberTable.vue'
import RegistrationPanel from '../components/RegistrationPanel.vue'

/** The people who work here: who they are, what they may do, and how others join. */
type Tab = 'members' | 'registration'

const session = useSession()
const { isAdmin, workspace } = useWorkspace()
const inviting = ref(false)

const tabs = computed(() => [
  { value: 'members' as Tab, label: t('team.members') },
  ...(platformAtLeast(session.user?.platform_role, 'admin') ? [{ value: 'registration' as Tab, label: t('team.registration') }] : []),
])
const param = useQueryParam<Tab>('tab')
const tab = computed<Tab>({
  get: () => tabs.value.find((o) => o.value === param.value)?.value ?? 'members',
  set: (value) => (param.value = value),
})
</script>

<template>
  <PageHead :title="t('nav.team')" :description="workspace?.name">
    <Segmented v-if="tabs.length > 1" v-model="tab" :options="tabs" :label="t('team.tabs')" />
    <UiButton v-if="isAdmin" kind="primary" icon="plus" data-testid="invite-member" @click="inviting = true">{{ t('team.invite') }}</UiButton>
  </PageHead>
  <div :key="tab" class="tp-scroll tp-table-box">
    <template v-if="tab === 'members'">
      <MemberTable />
      <InvitationList v-if="isAdmin" />
    </template>
    <RegistrationPanel v-else />
  </div>
  <InviteSheet v-model:open="inviting" />
</template>
