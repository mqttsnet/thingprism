<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'

import { useSignInFlow } from '@/features/accounts/signInFlow'
import { useVendors } from '@/features/accounts/vendors'
import { useWorkspaceId } from '@/shared/api/workspace'
import { reasonText } from '@/shared/i18n/reasons'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import AsyncState from '@/shared/ui/AsyncState.vue'
import Banner from '@/shared/ui/Banner.vue'
import EmptyState from '@/shared/ui/EmptyState.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'

import { useMyTeam, useTeamGroups, type MyShare } from '../api'
import { limitText, shareIcon, shareKey, shareName } from '../texts'
import { useTeamActions } from '../useTeamActions'
import WhoSeesWhat from './WhoSeesWhat.vue'

/** What a member sees of the team: what they were given, how much of it they used, and the way out. */
defineProps<{ team: string; /** Shown to an administrator, who only wants to see it: nothing is done from here. */ preview?: boolean }>()
const mine = useMyTeam()
const groups = useTeamGroups()
const actions = useTeamActions()
const signIn = useSignInFlow()
const { providerIcon } = useVendors()
const router = useRouter()
const workspaceId = useWorkspaceId()

/** Where each kind is used. */
const PAGES = { pool: 'gateway', seat: 'accounts', proxy: 'proxies', toolkit: 'toolkit' } as const
const usage = computed(() => {
  const data = mine.data.value
  if (!data) return ''
  const tokens = formatTokens(data.tokens)
  return data.limit === null ? t('team.mine.used', { tokens }) : t('team.mine.usedOf', { tokens, limit: limitText(data.limit) })
})
const waits = (share: MyShare) => share.kind === 'seat' && !share.account_id
const iconOf = (share: MyShare) => (share.kind === 'seat' && providerIcon(share.provider)) || shareIcon(share)
const show = (share: MyShare) => router.push({ name: PAGES[share.kind], params: { workspaceId: workspaceId.value } })

function useSeat(share: MyShare) {
  if (!share.provider || !share.target_id) return
  signIn.open({ kind: 'seat', providerId: share.provider, seatId: share.target_id, name: share.name }, () => void mine.refetch())
}
</script>

<template>
  <AsyncState :query="mine" :what="t('nav.team')">
    <div v-if="mine.data.value" class="page">
      <Banner v-if="mine.data.value.stopped" icon="pause">{{ reasonText(mine.data.value.stopped) }}</Banner>
      <p class="tp-sub">{{ usage }}</p>
      <h2 class="tp-heading">{{ t('team.mine.title') }}</h2>
      <EmptyState v-if="!mine.data.value.shares.length" icon="pool" :title="t('team.mine.nothing')" :description="t('team.mine.nothingHint')" />
      <SettingRow
        v-for="share in mine.data.value.shares"
        :key="shareKey(share)"
        :icon="iconOf(share)"
        :title="shareName(share)"
        :description="t(waits(share) ? 'team.mine.seatWaits' : `team.mine.hint.${share.kind}`)"
      >
        <UiButton v-if="waits(share)" kind="primary" :disabled="preview" @click="useSeat(share)">{{ t('team.mine.signIn') }}</UiButton>
        <UiButton v-else @click="show(share)">{{ t('team.mine.show') }}</UiButton>
      </SettingRow>
      <template v-if="groups.data.value?.length">
        <h2 class="tp-heading">{{ t('team.mine.groups') }}</h2>
        <SettingRow
          v-for="group in groups.data.value"
          :key="group.id"
          icon="team"
          :title="group.name"
          :description="
            group.monthly_tokens === null
              ? t('team.mine.groupUsed', { used: formatTokens(group.used_tokens) })
              : t('team.mine.groupBudget', { used: formatTokens(group.used_tokens), limit: limitText(group.monthly_tokens) })
          "
        />
      </template>
      <WhoSeesWhat />
      <UiButton v-if="!preview" kind="link" class="leave" @click="actions.leave(team)">{{ t('team.leave.action') }}</UiButton>
    </div>
  </AsyncState>
</template>

<style scoped>
.page {
  max-width: 680px;
}

h2 {
  margin: 18px 0 2px;
}

.leave {
  margin-top: 24px;
}
</style>
