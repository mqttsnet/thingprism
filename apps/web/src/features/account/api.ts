import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type SignedInDevice = Schemas['SessionOut']
export type AuthenticatorSetup = Schemas['TotpSetupOut']
export const ACTIVITY_PAGE = 20

export const useTwoStep = () => useQuery({ queryKey: ['auth-mfa'], queryFn: () => unwrap(api.GET('/api/auth/mfa')) })
export const useSignedIn = () => useQuery({ queryKey: ['auth-sessions'], queryFn: () => unwrap(api.GET('/api/auth/sessions')) })
export const useIdentities = () => useQuery({ queryKey: ['identities'], queryFn: () => unwrap(api.GET('/api/auth/identities')) })

export function useActivityLog(page: Readonly<Ref<number>>) {
  return useQuery({
    queryKey: computed(() => ['auth-activity', page.value]),
    queryFn: () => unwrap(api.GET('/api/auth/activity', { params: { query: { limit: ACTIVITY_PAGE, offset: page.value * ACTIVITY_PAGE } } })),
    placeholderData: keepPreviousData,
  })
}

/** What somebody does with their own sign-in. Everything here is written into the security log. */
export function useSecurityApi() {
  const client = useQueryClient()
  async function after<T>(work: Promise<T>): Promise<T> {
    const result = await work
    for (const key of ['auth-mfa', 'auth-sessions', 'auth-activity', 'identities']) void client.invalidateQueries({ queryKey: [key] })
    return result
  }
  return {
    changePassword: (current: string, next: string) =>
      after(unwrap(api.POST('/api/auth/password', { body: { current_password: current, new_password: next } }))),
    /** On one's own computer nobody was asked for one so far. */
    firstPassword: (email: string, next: string) =>
      after(unwrap(api.POST('/api/auth/password', { body: { email, new_password: next } }))),
    /** Whether the desktop app asks for the sign-in when it opens; to stop it one's own password is needed. */
    askAtStart: (asks: boolean, my_password?: string) => unwrap(api.PUT('/api/auth/app-start', { body: { asks, my_password } })),
    beginTwoStep: (password: string) => unwrap(api.POST('/api/auth/mfa/totp', { body: { password } })),
    confirmTwoStep: (code: string) => after(unwrap(api.POST('/api/auth/mfa/totp/confirm', { body: { code } }))),
    newRecoveryCodes: (password: string, code: string) =>
      after(unwrap(api.POST('/api/auth/mfa/recovery-codes', { body: { password, code } }))),
    endTwoStep: (password: string, code: string) => after(unwrap(api.POST('/api/auth/mfa/disable', { body: { password, code } }))),
    signOut: (id: string) => after(unwrap(api.DELETE('/api/auth/sessions/{session_id}', { params: { path: { session_id: id } } }))),
    signOutOthers: () => after(unwrap(api.POST('/api/auth/sessions/sign-out-others'))),
    unlink: (provider: Schemas['OAuthProvider']) =>
      after(unwrap(api.DELETE('/api/auth/identities/{provider}', { params: { path: { provider } } }))),
  }
}
