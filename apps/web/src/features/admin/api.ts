import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type AdminUser = Schemas['AdminUser']
export type UserUpdate = Schemas['UserUpdate']
export type UserStatus = Schemas['UserStatus']
export type NewUserIn = Schemas['NewUserIn']
export type SystemOut = Schemas['SystemOut']
export type RegistrationSettings = Schemas['RegistrationSettings']
export type RegistrationMode = Schemas['RegistrationMode']
export type SignupLink = Schemas['SignupLinkOut']
export type SignupLinkIn = Schemas['SignupLinkIn']
export type AdminWorkspace = Schemas['AdminWorkspace']
export type WorkspacePlan = Schemas['WorkspacePlan']

export type SecurityGroup = Schemas['SecurityGroup']

export const USERS_PER_PAGE = 50
export const SECURITY_PER_PAGE = 50
export const WORKSPACES_PER_PAGE = 50

export interface UserFilter {
  q: string
  status?: UserStatus
  page: number
}

export function useUsers(filter: MaybeRefOrGetter<UserFilter>) {
  return useQuery({
    queryKey: computed(() => ['admin-users', toValue(filter)]),
    queryFn: () => {
      const { q, status, page } = toValue(filter)
      return unwrap(
        api.GET('/api/admin/users', {
          params: {
            query: { q: q.trim() || undefined, status, limit: USERS_PER_PAGE, offset: (page - 1) * USERS_PER_PAGE },
          },
        }),
      )
    },
    placeholderData: keepPreviousData,
  })
}

const user = (userId: string) => ({ params: { path: { user_id: userId } } })

export const createUser = (body: NewUserIn) => unwrap(api.POST('/api/admin/users', { body }))

export const updateUser = (userId: string, body: UserUpdate) =>
  unwrap(api.PATCH('/api/admin/users/{user_id}', { ...user(userId), body }))

export const approveUser = (userId: string) => unwrap(api.POST('/api/admin/users/{user_id}/approve', user(userId)))

export const rejectUser = (userId: string) => unwrap(api.DELETE('/api/admin/users/{user_id}', user(userId)))

export const resetUserMfa = (userId: string) =>
  unwrap(api.DELETE('/api/admin/users/{user_id}/mfa', { params: { path: { user_id: userId } } }))

export const setUserPassword = (userId: string, password: string) =>
  unwrap(api.PUT('/api/admin/users/{user_id}/password', { ...user(userId), body: { password } }))

/** Sends the person a link to choose the password with. Nobody else sees the link. */
export const sendPasswordLink = (userId: string) => unwrap(api.POST('/api/admin/users/{user_id}/password-link', user(userId)))

export const createUserWorkspace = (userId: string, name: string) =>
  unwrap(api.POST('/api/admin/users/{user_id}/workspaces', { ...user(userId), body: { name } }))

// ---------------------------------------------------------------- sign-up links

export function useSignupLinks() {
  return useQuery({ queryKey: ['admin-signup-links'], queryFn: () => unwrap(api.GET('/api/admin/signup-links')) })
}

export const createSignupLink = (body: SignupLinkIn) => unwrap(api.POST('/api/admin/signup-links', { body }))

export const revokeSignupLink = (linkId: string) =>
  unwrap(api.DELETE('/api/admin/signup-links/{link_id}', { params: { path: { link_id: linkId } } }))

/** The address people open to sign up with a link's code. */
export function signupUrl(code: string, base = globalThis.location.origin): string {
  return `${base}/register?invite=${encodeURIComponent(code)}`
}

// ---------------------------------------------------------------- workspaces

/** `user`: only the workspaces that user belongs to. */
export function useAdminWorkspaces(filter: MaybeRefOrGetter<{ q: string; user?: string; page: number }>) {
  return useQuery({
    queryKey: computed(() => ['admin-workspaces', toValue(filter)]),
    queryFn: () => {
      const { q, user, page } = toValue(filter)
      return unwrap(
        api.GET('/api/admin/workspaces', {
          params: {
            query: {
              q: q.trim() || undefined,
              user,
              limit: WORKSPACES_PER_PAGE,
              offset: (page - 1) * WORKSPACES_PER_PAGE,
            },
          },
        }),
      )
    },
    placeholderData: keepPreviousData,
  })
}

export const putWorkspacePlan = (workspaceId: string, body: WorkspacePlan) =>
  unwrap(api.PUT('/api/admin/workspaces/{workspace_id}/plan', { params: { path: { workspace_id: workspaceId } }, body }))

export function useWorkspaceDefaults() {
  return useQuery({ queryKey: ['admin-workspace-defaults'], queryFn: () => unwrap(api.GET('/api/admin/workspace-defaults')) })
}

export const putWorkspaceDefaults = (body: WorkspacePlan) => unwrap(api.PUT('/api/admin/workspace-defaults', { body }))

// ---------------------------------------------------------------- system

export function useSystem() {
  return useQuery({ queryKey: ['admin-system'], queryFn: () => unwrap(api.GET('/api/admin/system')) })
}

/** Whether a link can be mailed: with mail, and with an address the link can lead to. False while not known. */
export function useCanSendLinks() {
  const system = useSystem()
  return computed(() => !!system.data.value?.mail_configured && !!system.data.value.public_url)
}

export const putRegistration = (body: RegistrationSettings) =>
  unwrap(api.PUT('/api/admin/system/registration', { body }))

/** Whether this server keeps the locked lists of people who sync their computers. */
export const allowSync = (allowed: boolean) => unwrap(api.PUT('/api/vault/allowed', { body: { allowed } }))

export const sendTestMail = () => unwrap(api.POST('/api/admin/system/mail-test'))

// ---------------------------------------------------------------- security log

export function useSecurityLog(filter: MaybeRefOrGetter<{ group?: SecurityGroup; failures: boolean; ip: string; page: number }>) {
  return useQuery({
    queryKey: computed(() => ['security-events', toValue(filter)]),
    queryFn: () => {
      const { group, failures, ip, page } = toValue(filter)
      return unwrap(
        api.GET('/api/admin/security-events', {
          params: { query: { group, failures: failures || undefined, ip: ip || undefined, limit: SECURITY_PER_PAGE, offset: page * SECURITY_PER_PAGE } },
        }),
      )
    },
    placeholderData: keepPreviousData,
  })
}
