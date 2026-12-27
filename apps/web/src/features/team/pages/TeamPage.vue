<script setup lang="ts">
import { ref } from 'vue'

import { useWorkspace } from '@/app/useWorkspace'
import { t } from '@/shared/i18n/text'
import PageHead from '@/shared/ui/PageHead.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import InvitationList from '../components/InvitationList.vue'
import InviteSheet from '../components/InviteSheet.vue'
import MemberTable from '../components/MemberTable.vue'

/** The people who work here: who they are, what they may do, and how others join. */
const { isAdmin, workspace } = useWorkspace()
const inviting = ref(false)
</script>

<template>
  <PageHead :title="t('nav.team')" :description="workspace?.name">
    <UiButton v-if="isAdmin" kind="primary" icon="plus" data-testid="invite-member" @click="inviting = true">{{ t('team.invite') }}</UiButton>
  </PageHead>
  <div class="tp-scroll tp-table-box">
    <MemberTable />
    <InvitationList v-if="isAdmin" />
  </div>
  <InviteSheet v-model:open="inviting" />
</template>
