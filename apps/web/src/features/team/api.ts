import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type Member = Schemas['MemberOut']
export type Invitation = Schemas['InvitationOut']
export type InvitationCreated = Schemas['InvitationCreated']
export type InvitationInfo = Schemas['InvitationInfo']
export type MemberRole = Schemas['Role']

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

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
