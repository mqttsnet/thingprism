import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type UserSummary = Schemas['UserSummary']
export type UserUpdate = Schemas['UserUpdate']
export type NewUserIn = Schemas['NewUserIn']
export type SystemOut = Schemas['SystemOut']
export type RegistrationSettings = Schemas['RegistrationSettings']

export const USERS_PER_PAGE = 50

export function useUsers(filter: MaybeRefOrGetter<{ q: string; page: number }>) {
  return useQuery({
    queryKey: computed(() => ['admin-users', toValue(filter)]),
    queryFn: () => {
      const { q, page } = toValue(filter)
      return unwrap(
        api.GET('/api/admin/users', {
          params: { query: { q: q.trim() || undefined, limit: USERS_PER_PAGE, offset: (page - 1) * USERS_PER_PAGE } },
        }),
      )
    },
    placeholderData: keepPreviousData,
  })
}

export const createUser = (body: NewUserIn) => unwrap(api.POST('/api/admin/users', { body }))

export const updateUser = (userId: string, body: UserUpdate) =>
  unwrap(api.PATCH('/api/admin/users/{user_id}', { params: { path: { user_id: userId } }, body }))

export const resetUserMfa = (userId: string) =>
  unwrap(api.DELETE('/api/admin/users/{user_id}/mfa', { params: { path: { user_id: userId } } }))

export const setUserPassword = (userId: string, password: string) =>
  unwrap(api.PUT('/api/admin/users/{user_id}/password', { params: { path: { user_id: userId } }, body: { password } }))

export function useSystem() {
  return useQuery({ queryKey: ['admin-system'], queryFn: () => unwrap(api.GET('/api/admin/system')) })
}

export const putRegistration = (body: RegistrationSettings) =>
  unwrap(api.PUT('/api/admin/system/registration', { body }))

export const sendTestMail = () => unwrap(api.POST('/api/admin/system/mail-test'))
