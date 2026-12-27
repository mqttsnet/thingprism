<script setup lang="ts">
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { useSession } from '@/app/auth/session'
import { usePreferences } from '@/app/preferences'
import { useWorkspace } from '@/app/useWorkspace'
import { attempt } from '@/shared/api/attempt'
import { t } from '@/shared/i18n/text'
import { maskEmail } from '@/shared/lib/email'
import { sinceText } from '@/shared/lib/time'
import { useNow } from '@/shared/lib/useNow'
import ActionMenu, { type MenuAction } from '@/shared/ui/ActionMenu.vue'
import AsyncState from '@/shared/ui/AsyncState.vue'
import { choose, confirm } from '@/shared/ui/dialogs'
import { toastDone } from '@/shared/ui/toast'

import { removeMember, updateMemberRole, useMembers, type Member, type MemberRole } from '../api'

/** Who is in the team and what they may do. Owners change everybody, admins everybody below them. */
const { workspaceId, role, isAdmin } = useWorkspace()
const session = useSession()
const preferences = usePreferences()
const client = useQueryClient()
const members = useMembers(workspaceId)
const now = useNow()

const isOwner = computed(() => role.value === 'owner')
/** Roles the reader may hand out. */
const roles = computed<MemberRole[]>(() => (isOwner.value ? ['owner', 'admin', 'member', 'viewer'] : ['member', 'viewer']))
const manageable = (member: Member) =>
  isAdmin.value && member.user_id !== session.user?.id && (isOwner.value || roles.value.includes(member.role))

const refresh = () => client.invalidateQueries({ queryKey: ['members', workspaceId.value] })

async function changeRole(member: Member) {
  const next = await choose({
    title: t('team.pickRole', { name: member.display_name }),
    options: roles.value.map((r) => ({ value: r, label: t(`roles.${r}`), hint: t(`team.roleHint.${r}`), chosen: r === member.role })),
  })
  if (!next || next === member.role) return
  if (await attempt(updateMemberRole(workspaceId.value, member.user_id, next as MemberRole), t('common.failed'))) {
    toastDone(t('team.roleChanged', { name: member.display_name, role: t(`roles.${next}`) }))
  }
  await refresh()
}

async function remove(member: Member) {
  const sure = await confirm({
    title: t('team.removeTitle', { name: member.display_name }),
    description: t('team.removeText'),
    action: t('team.remove'),
  })
  if (!sure) return
  if (await attempt(removeMember(workspaceId.value, member.user_id), t('common.failed'))) {
    toastDone(t('team.removed', { name: member.display_name }))
  }
  await refresh()
}

const menu = (member: Member): MenuAction[] => [
  { key: 'role', icon: 'team', label: t('team.changeRole'), run: () => void changeRole(member) },
  { key: 'remove', icon: 'trash', label: t('team.remove'), run: () => void remove(member) },
]
</script>

<template>
  <AsyncState :query="members" :what="t('team.members')">
    <table class="tp-table">
      <thead>
        <tr>
          <th>{{ t('team.column.member') }}</th>
          <th>{{ t('team.column.role') }}</th>
          <th class="col-mid">{{ t('team.column.joined') }}</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="member in members.data.value" :key="member.user_id" data-testid="member-row" :data-email="member.email">
          <td>
            <b class="tp-strong">{{ member.display_name }}</b>
            <span v-if="member.user_id === session.user?.id" class="tp-sub"> · {{ t('team.you') }}</span>
            <div class="tp-sub">{{ preferences.hideEmails ? maskEmail(member.email) : member.email }}</div>
          </td>
          <td><span class="role">{{ t(`roles.${member.role}`) }}</span></td>
          <td class="col-mid tp-sub">{{ sinceText(member.joined_at, now) }}</td>
          <td class="cell-actions">
            <div>
              <ActionMenu v-if="manageable(member)" :actions="menu(member)" :label="t('team.moreFor', { name: member.display_name })" />
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </AsyncState>
</template>

<style scoped>
.role {
  padding: 1px 8px;
  border-radius: var(--tp-radius-s);
  background: var(--tp-soft-strong);
  font-size: 11.5px;
  font-weight: 600;
}
</style>
