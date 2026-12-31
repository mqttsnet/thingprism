<script setup lang="ts">
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { useEmailText } from '@/app/emailText'
import { useWorkspace } from '@/app/useWorkspace'
import { useVendors } from '@/features/accounts/vendors'
import type { Days } from '@/features/usage/api'
import { t } from '@/shared/i18n/text'
import { formatTokens } from '@/shared/lib/format'
import { sinceText } from '@/shared/lib/time'
import { useLast } from '@/shared/lib/useLast'
import { useNow } from '@/shared/lib/useNow'
import Avatar from '@/shared/ui/Avatar.vue'
import Drawer from '@/shared/ui/Drawer.vue'
import DrawerSection from '@/shared/ui/DrawerSection.vue'
import SettingRow from '@/shared/ui/SettingRow.vue'
import UiButton from '@/shared/ui/UiButton.vue'
import UiSwitch from '@/shared/ui/UiSwitch.vue'

import { useCustomRoles, useShares, useTeamMembers, useTeamUsage, type MemberRole, type SharedThing, type TeamMember } from '../api'
import { limitText, shareIcon, shareKey, shareName, workedText } from '../texts'
import { useTeamActions } from '../useTeamActions'

/** One member: role, what they used lately, what they may use, and how much of it. */
const id = defineModel<string | null>('id', { required: true })
const emit = defineEmits<{ remove: [member: TeamMember] }>()

const session = useSession()
const emailText = useEmailText()
const { role } = useWorkspace()
const members = useTeamMembers()
const shares = useShares()
const customRoles = useCustomRoles()
const usage = useTeamUsage(ref<Days>(30), ref('member' as const))
const actions = useTeamActions()
const { providerIcon } = useVendors()
const now = useNow()

const current = computed(() => members.data.value?.find((m) => m.user_id === id.value))
const open = computed({ get: () => !!current.value, set: (is) => is || (id.value = null) })
const member = useLast(() => current.value)

const isOwner = computed(() => role.value === 'owner')
/** Roles the reader may hand out. */
const roles = computed<MemberRole[]>(() => (isOwner.value ? ['owner', 'admin', 'member', 'viewer'] : ['member', 'viewer']))
const manageable = computed(
  () => !!member.value && member.value.user_id !== session.user?.id && (isOwner.value || roles.value.includes(member.value.role)),
)
const rows = computed(() => usage.data.value?.groups.find((g) => g.id === member.value?.user_id)?.rows ?? [])
const has = (thing: SharedThing) => !!member.value?.shares.some((s) => shareKey(s) === shareKey(thing))
const roleDescription = computed(() => {
  const currentMember = member.value
  if (!currentMember) return ''
  if (currentMember.custom_role_id) {
    const found = customRoles.data.value?.find((r) => r.id === currentMember.custom_role_id)
    if (found?.description) return found.description
  }
  return t(`team.roleHint.${currentMember.role}`)
})
const limitHint = computed(() =>
  member.value
    ? [t(member.value.own_limit ? 'team.limit.own' : 'team.limit.asTeam'), t('team.limit.used', { tokens: formatTokens(member.value.tokens) })].join(' · ')
    : '',
)
</script>

<template>
  <Drawer v-model:open="open" :title="member?.display_name ?? ''">
    <template #icon><Avatar v-if="member" :id="member.user_id" :name="member.display_name" /></template>
    <template #subtitle>{{ emailText(member?.email) }}</template>
    <template v-if="member">
      <DrawerSection :title="t('team.role')">
        <SettingRow
          :title="member.custom_role_name || t(`roles.${member.role}`)"
          :description="roleDescription"
          dense
        >
          <UiButton
            v-if="manageable"
            kind="link"
            @click="actions.changeRole(member, roles, isOwner ? (customRoles.data.value ?? []) : [])"
          >
            {{ t('common.change') }}
          </UiButton>
        </SettingRow>
      </DrawerSection>

      <DrawerSection v-if="rows.length" :title="t('team.usage.lately')">
        <SettingRow
          v-for="row in rows"
          :key="row.account_id"
          :icon="providerIcon(row.provider) ?? 'key'"
          :title="row.account_name"
          :description="row.last_at ? t('team.usage.last', { when: sinceText(row.last_at, now) }) : undefined"
          dense
        >
          <span class="numbers">
            <b class="tp-number">{{ formatTokens(row.tokens) }}</b>
            <span class="tp-sub">{{ workedText(row.seconds) }}</span>
          </span>
        </SettingRow>
      </DrawerSection>

      <DrawerSection :title="t('team.share.mayUse')">
        <p v-if="!shares.data.value?.length" class="tp-sub">{{ t('team.share.emptyTitle') }}</p>
        <SettingRow v-for="thing in shares.data.value" :key="shareKey(thing)" :icon="shareIcon(thing)" :title="shareName(thing)" dense>
          <UiSwitch :model-value="has(thing)" :label="shareName(thing)" @update:model-value="(on) => member && actions.share(thing, member, on)" />
        </SettingRow>
      </DrawerSection>

      <DrawerSection :title="t('team.limit.title')">
        <SettingRow :title="limitText(member.limit)" :description="limitHint" dense>
          <UiButton kind="link" @click="actions.changeLimit(member)">{{ t('common.change') }}</UiButton>
        </SettingRow>
      </DrawerSection>

      <p v-if="member.private_accounts" class="tp-sub">{{ t('team.privateAccounts', { count: member.private_accounts }) }}</p>
      <UiButton v-if="manageable" icon="trash" class="remove" @click="emit('remove', member)">{{ t('team.remove') }}</UiButton>
    </template>
  </Drawer>
</template>

<style scoped>
.numbers {
  display: grid;
  text-align: right;
}

.numbers b {
  font-weight: 600;
}

.remove {
  margin-top: 16px;
}
</style>
