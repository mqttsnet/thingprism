<script setup lang="ts">
import { IconCopy, IconLink } from '@tabler/icons-vue'
import { NAlert, NButton, NCard, NForm, NFormItem, NInput, NInputNumber, NModal, NSelect, NTag, useDialog, useMessage } from 'naive-ui'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { useSession } from '@/app/auth/session'
import { ROLE_LABELS, type Role } from '@/app/navigation'
import { useWorkspace } from '@/app/useWorkspace'
import { errorText } from '@/shared/api/client'
import { formatDateTime, formatTime } from '@/shared/lib/format'

import {
  createInvitation,
  INVITATION_STATUS,
  invitationLink,
  removeMember,
  revokeInvitation,
  ROLE_HINTS,
  updateMemberRole,
  useInvitations,
  useMembers,
  type Member,
  type MemberRole,
} from '../api'

/** Members and their roles; admins invite with a link and change roles. */
const { workspaceId, role, isAdmin } = useWorkspace()
const session = useSession()
const message = useMessage()
const dialog = useDialog()
const queryClient = useQueryClient()
const members = useMembers(workspaceId)
const invitations = useInvitations(workspaceId)
const isOwner = computed(() => role.value === 'owner')
const pending = computed(() => (invitations.data.value ?? []).filter((i) => i.status === 'pending'))
const past = computed(() => (invitations.data.value ?? []).filter((i) => i.status !== 'pending').slice(0, 10))

/** Roles the current member may hand out: owners any, admins up to operator. */
const roleOptions = computed(() =>
  (['owner', 'admin', 'operator', 'editor', 'viewer'] as MemberRole[])
    .filter((r) => isOwner.value || !['owner', 'admin'].includes(r))
    .map((r) => ({ label: `${ROLE_LABELS[r as Role]} — ${ROLE_HINTS[r]}`, value: r })),
)

const inviting = ref(false)
const form = ref({ role: 'editor' as MemberRole, email: '', note: '', days: 7 })
const created = ref<string | null>(null)
const saving = ref(false)

function refresh() {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: ['members', workspaceId.value] }),
    queryClient.invalidateQueries({ queryKey: ['invitations', workspaceId.value] }),
  ])
}

function canManage(member: Member) {
  if (!isAdmin.value || member.user_id === session.user?.id) return false
  return isOwner.value || !['owner', 'admin'].includes(member.role)
}

async function changeRole(member: Member, next: MemberRole) {
  try {
    await updateMemberRole(workspaceId.value, member.user_id, next)
    message.success(`${member.display_name} 现在是${ROLE_LABELS[next as Role]}`)
  } catch (error) {
    message.error(errorText(error, '修改失败'))
  }
  await refresh()
}

function remove(member: Member) {
  dialog.warning({
    title: `把 ${member.display_name} 移出工作区？`,
    content: '移出后不能再访问这个工作区，授权给 TA 的平台账号也会收回。TA 写的作品和发布记录会保留。',
    positiveText: '移出',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await removeMember(workspaceId.value, member.user_id)
      } catch (error) {
        message.error(errorText(error, '移出失败'))
      }
      await refresh()
    },
  })
}

async function invite() {
  saving.value = true
  try {
    const result = await createInvitation(workspaceId.value, {
      role: form.value.role,
      email: form.value.email.trim() || null,
      note: form.value.note.trim(),
      days: form.value.days,
    })
    created.value = invitationLink(result.token)
    await refresh()
  } catch (error) {
    message.error(errorText(error, '邀请没有创建'))
  } finally {
    saving.value = false
  }
}

function openInvite() {
  form.value = { role: 'editor', email: '', note: '', days: 7 }
  created.value = null
  inviting.value = true
}

async function copy(text: string) {
  await navigator.clipboard.writeText(text)
  message.success('链接已复制')
}

async function revoke(id: string) {
  try {
    await revokeInvitation(workspaceId.value, id)
  } catch (error) {
    message.error(errorText(error, '撤销失败'))
  }
  await refresh()
}
</script>

<template>
  <NCard title="成员" size="small" class="block">
    <template v-if="isAdmin" #header-extra>
      <NButton type="primary" size="small" data-testid="invite-member" @click="openInvite">
        <template #icon><IconLink :size="16" /></template>
        邀请成员
      </NButton>
    </template>
    <table class="table">
      <thead>
        <tr>
          <th>成员</th>
          <th>角色</th>
          <th>加入时间</th>
          <th />
        </tr>
      </thead>
      <tbody>
        <tr v-for="m in members.data.value ?? []" :key="m.user_id" data-testid="member-row" :data-email="m.email">
          <td>
            <strong>{{ m.display_name }}</strong>
            <span v-if="m.user_id === session.user?.id" class="tp-muted">（你）</span>
            <div class="tp-muted small">{{ m.email }}</div>
          </td>
          <td class="role">
            <NSelect
              v-if="canManage(m)"
              size="small"
              :value="m.role"
              :options="roleOptions.map((o) => ({ ...o, label: ROLE_LABELS[o.value as Role] }))"
              :aria-label="`${m.display_name} 的角色`"
              @update:value="(v: MemberRole) => changeRole(m, v)"
            />
            <NTag v-else size="small" :bordered="false">{{ ROLE_LABELS[m.role as Role] }}</NTag>
          </td>
          <td class="tp-muted small">{{ formatTime(m.joined_at) }}</td>
          <td class="ops">
            <NButton v-if="canManage(m)" size="tiny" quaternary type="error" @click="remove(m)">移出</NButton>
          </td>
        </tr>
      </tbody>
    </table>
  </NCard>

  <NCard v-if="isAdmin" title="邀请" size="small" class="block">
    <p v-if="!pending.length && !past.length" class="tp-muted small">还没有邀请过人。</p>
    <ul class="invites">
      <li v-for="i in [...pending, ...past]" :key="i.id" data-testid="invitation-row">
        <NTag size="small" :type="INVITATION_STATUS[i.status]?.tone ?? 'default'" round>{{ INVITATION_STATUS[i.status]?.label ?? i.status }}</NTag>
        <span>{{ ROLE_LABELS[i.role as Role] }}</span>
        <span class="tp-muted small">{{ i.email ?? '任何人' }}<template v-if="i.note"> · {{ i.note }}</template></span>
        <span class="tp-muted small grow">{{ i.status === 'pending' ? `${formatDateTime(i.expires_at)} 前有效` : formatTime(i.created_at) }}</span>
        <NButton v-if="i.status === 'pending'" size="tiny" quaternary @click="revoke(i.id)">撤销</NButton>
      </li>
    </ul>
  </NCard>

  <NModal v-model:show="inviting" preset="card" title="邀请成员" style="width: min(520px, 94vw)">
    <template v-if="!created">
      <NForm label-placement="top" @submit.prevent="invite">
        <NFormItem label="角色">
          <NSelect v-model:value="form.role" :options="roleOptions" data-testid="invite-role" />
        </NFormItem>
        <NFormItem label="限定邮箱（可选）">
          <NInput v-model:value="form.email" placeholder="只允许这个邮箱用链接加入" />
        </NFormItem>
        <NFormItem label="备注（可选）">
          <NInput v-model:value="form.note" maxlength="80" placeholder="例如：新来的运营同事" />
        </NFormItem>
        <NFormItem label="有效天数">
          <NInputNumber v-model:value="form.days" :min="1" :max="30" />
        </NFormItem>
        <div class="actions">
          <NButton @click="inviting = false">取消</NButton>
          <NButton type="primary" attr-type="submit" :loading="saving" data-testid="invite-create">生成邀请链接</NButton>
        </div>
      </NForm>
    </template>
    <template v-else>
      <NAlert type="success" :show-icon="false">把链接发给对方。链接只显示这一次，用过一次就失效。</NAlert>
      <div class="link">
        <code data-testid="invite-link">{{ created }}</code>
        <NButton size="small" @click="copy(created)">
          <template #icon><IconCopy :size="14" /></template>
          复制
        </NButton>
      </div>
      <div class="actions">
        <NButton type="primary" @click="inviting = false">完成</NButton>
      </div>
    </template>
  </NModal>
</template>

<style scoped>
.block {
  margin-bottom: 16px;
}

.table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.table th {
  padding: 6px 8px;
  border-bottom: 1px solid var(--tp-border);
  color: var(--tp-text-muted);
  font-weight: 500;
  text-align: left;
}

.table td {
  padding: 8px;
  border-bottom: 1px solid var(--tp-border);
}

.role {
  width: 160px;
}

.ops {
  text-align: right;
}

.small {
  font-size: 12px;
}

.invites {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.invites li {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
}

.grow {
  flex: 1;
}


.link {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding: 8px 10px;
  border-radius: var(--tp-radius);
  background: var(--tp-page);
}

.link code {
  flex: 1;
  word-break: break-all;
  font-size: 12px;
}

.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}
</style>
