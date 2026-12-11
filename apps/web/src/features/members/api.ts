import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type Member = Schemas['MemberOut']
export type Invitation = Schemas['InvitationOut']
export type InvitationCreated = Schemas['InvitationCreated']
export type InvitationInfo = Schemas['InvitationInfo']
export type MemberRole = Schemas['Role']

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

export const INVITATION_STATUS: Record<string, { label: string; tone: 'success' | 'default' | 'warning' | 'info' }> = {
  pending: { label: '等待加入', tone: 'info' },
  accepted: { label: '已加入', tone: 'success' },
  expired: { label: '已过期', tone: 'default' },
  revoked: { label: '已撤销', tone: 'warning' },
}

/** What each role may do, shown where roles are chosen. */
export const ROLE_HINTS: Record<MemberRole, string> = {
  owner: '全部权限，包括设置管理员和所有者',
  admin: '管理成员、账号、代理、执行节点和 AI 模型',
  operator: '编辑内容，用授权给自己的账号发布、登录和接管',
  editor: '写作、编辑平台稿、管理素材',
  viewer: '只能查看',
}

export function useMembers(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['members', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/members', { params: { path: ws(toValue(workspaceId)) } })),
  })
}

export function updateMemberRole(workspaceId: string, userId: string, role: MemberRole) {
  return unwrap(
    api.PATCH('/api/workspaces/{workspace_id}/members/{user_id}', {
      params: { path: { ...ws(workspaceId), user_id: userId } },
      body: { role },
    }),
  )
}

export function removeMember(workspaceId: string, userId: string) {
  return unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/members/{user_id}', { params: { path: { ...ws(workspaceId), user_id: userId } } }),
  )
}

export function useInvitations(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['invitations', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/invitations', { params: { path: ws(toValue(workspaceId)) } })),
  })
}

export function createInvitation(workspaceId: string, body: Schemas['InvitationCreate']) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/invitations', { params: { path: ws(workspaceId) }, body }))
}

export function revokeInvitation(workspaceId: string, invitationId: string) {
  return unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/invitations/{invitation_id}', {
      params: { path: { ...ws(workspaceId), invitation_id: invitationId } },
    }),
  )
}

export function invitationLink(token: string): string {
  return `${location.origin}/invite/${token}`
}

export function getInvitation(token: string) {
  return unwrap(api.GET('/api/invitations/{token}', { params: { path: { token } } }))
}

export function acceptInvitation(token: string, body: Schemas['InvitationAccept']) {
  return unwrap(api.POST('/api/invitations/{token}/accept', { params: { path: { token } }, body }))
}

export type Permission = Schemas['PermissionOut']

/** The permission catalogue and which roles hold each permission; the same for every workspace. */
export function usePermissions() {
  return useQuery({ queryKey: ['permissions'], queryFn: () => unwrap(api.GET('/api/roles')), staleTime: Infinity })
}
