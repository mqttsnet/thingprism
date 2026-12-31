import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter, type Ref } from 'vue'

import { timeZone, type Days } from '@/features/usage/api'
import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

export type Member = Schemas['MemberOut']
export type Invitation = Schemas['InvitationOut']
export type InvitationCreated = Schemas['InvitationCreated']
export type InvitationInfo = Schemas['InvitationInfo']
export type MemberRole = Schemas['Role']
export type TeamMember = Schemas['TeamMember']
export type TeamGroup = Schemas['TeamGroupOut']
export type CustomRole = Schemas['CustomRoleOut']
export type PermissionItem = Schemas['PermissionOut']
export type SharedThing = Schemas['SharedThing']
export type ShareRef = Schemas['ShareRef']
export type MyShare = Schemas['MyShare']
export type TeamUsage = Schemas['TeamUsage']
export type TeamSettings = Schemas['UsageSettingsIO']
export type LeftToDo = Schemas['LeftToDo']
export type UsageBy = 'member' | 'account'

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

/** Without what anybody used: for everybody in the team. */
export function useMembers(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['members', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/members', { params: { path: ws(toValue(workspaceId)) } })),
  })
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

// ---------------------------------------------------------------- what the team shares

/** The members with what they were given and used this month; for administrators. */
export function useTeamMembers() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['team', workspaceId, 'members'],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/team/members', { params: inWorkspace(workspaceId.value) })),
    refetchInterval: 60_000,
  })
}

export function useShares(enabled: Readonly<Ref<boolean>> | boolean = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['team', workspaceId, 'shares'],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/team/shares', { params: inWorkspace(workspaceId.value) })),
    enabled,
  })
}

export function useTeamSettings() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['team', workspaceId, 'settings'],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/team/settings', { params: inWorkspace(workspaceId.value) })),
  })
}

export function useTeamUsage(days: Readonly<Ref<Days>>, by: Readonly<Ref<UsageBy>>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['team', workspaceId, 'usage', days, by],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/team/usage', {
          params: { ...inWorkspace(workspaceId.value), query: { days: String(days.value) as `${Days}`, by: by.value, tz: timeZone() } },
        }),
      ),
    placeholderData: keepPreviousData,
  })
}

export const teamUsageExportUrl = (workspaceId: string, days: Days, by: UsageBy) =>
  `/api/workspaces/${workspaceId}/team/usage/export?days=${days}&by=${by}&tz=${encodeURIComponent(timeZone())}`

/** What the reader has been given. */
export function useMyTeam() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['team', workspaceId, 'mine'],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/team/mine', { params: inWorkspace(workspaceId.value) })),
  })
}

export function useTeamGroups() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['team', workspaceId, 'groups'],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/team/groups', { params: inWorkspace(workspaceId.value) })),
  })
}

export function useCustomRoles() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['roles', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/roles', { params: inWorkspace(workspaceId.value) })),
  })
}

export function usePermissionsCatalog() {
  return useQuery({
    queryKey: ['permissions-catalog'],
    queryFn: () => unwrap(api.GET('/api/roles')),
    staleTime: 300_000,
  })
}

export function useTeamApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const here = () => ({ params: inWorkspace(workspaceId.value) })
  const member = (userId: string) => ({ params: inWorkspace(workspaceId.value, { user_id: userId }) })
  const seat = (seatId: string) => ({ params: inWorkspace(workspaceId.value, { seat_id: seatId }) })
  const group = (groupId: string) => ({ params: inWorkspace(workspaceId.value, { group_id: groupId }) })
  const customRole = (roleId: string) => ({ params: inWorkspace(workspaceId.value, { role_id: roleId }) })

  async function after<T>(work: Promise<T>): Promise<T> {
    try {
      return await work
    } finally {
      for (const key of ['team', 'members', 'roles']) void client.invalidateQueries({ queryKey: [key, workspaceId.value] })
    }
  }

  return {
    setRole: (userId: string, role: MemberRole, customRoleId: string | null = null) =>
      after(
        unwrap(
          api.PATCH('/api/workspaces/{workspace_id}/members/{user_id}', {
            ...member(userId),
            body: { role, custom_role_id: customRoleId },
          }),
        ),
      ),
    /** `own` false: whatever the team's setting is. `tokens` null: as many as they like. */
    setLimit: (userId: string, body: Schemas['LimitIn']) =>
      after(unwrap(api.PUT('/api/workspaces/{workspace_id}/team/members/{user_id}/limit', { ...member(userId), body }))),
    removalOf: (userId: string) => unwrap(api.GET('/api/workspaces/{workspace_id}/team/members/{user_id}/removal', member(userId))),
    remove: (userId: string) => after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/members/{user_id}', member(userId)))),
    leave: () => unwrap(api.POST('/api/workspaces/{workspace_id}/leave', here())),
    share: (body: Schemas['ShareChange']) => after(unwrap(api.PUT('/api/workspaces/{workspace_id}/team/shares', { ...here(), body }))),
    saveSettings: (body: TeamSettings) => after(unwrap(api.PUT('/api/workspaces/{workspace_id}/team/settings', { ...here(), body }))),
    addSeats: (body: Schemas['SeatPlanIn']) => after(unwrap(api.POST('/api/workspaces/{workspace_id}/team/seats', { ...here(), body }))),
    changeSeats: (seatId: string, body: Schemas['SeatPlanUpdate']) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/team/seats/{seat_id}', { ...seat(seatId), body }))),
    removeSeats: (seatId: string) => after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/team/seats/{seat_id}', seat(seatId)))),
    createGroup: (body: Schemas['TeamGroupIn']) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/team/groups', { ...here(), body }))),
    updateGroup: (groupId: string, body: Schemas['TeamGroupUpdate']) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/team/groups/{group_id}', { ...group(groupId), body }))),
    deleteGroup: (groupId: string) =>
      after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/team/groups/{group_id}', group(groupId)))),
    changeGroupShare: (groupId: string, body: Schemas['TeamGroupShareChange']) =>
      after(unwrap(api.PUT('/api/workspaces/{workspace_id}/team/groups/{group_id}/shares', { ...group(groupId), body }))),
    createCustomRole: (body: Schemas['CustomRoleIn']) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/roles', { ...here(), body }))),
    updateCustomRole: (roleId: string, body: Schemas['CustomRoleUpdate']) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/roles/{role_id}', { ...customRole(roleId), body }))),
    deleteCustomRole: (roleId: string) =>
      after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/roles/{role_id}', customRole(roleId)))),
  }
}
