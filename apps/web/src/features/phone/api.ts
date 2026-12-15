import { useQuery, useQueryClient } from '@tanstack/vue-query'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type PhoneInfo = Schemas['PhoneInfo']
export type PhoneAddress = Schemas['PhoneAddress']
export type PhoneAccess = Schemas['PhoneAccessOut']
export type PairingCode = Schemas['PairingCodeOut']
export type Device = Schemas['SessionOut']

/** Where a phone can reach this server, and 允许手机连接 (desktop and source installs). */
export function usePhoneInfo() {
  return useQuery({ queryKey: ['phone-info'], queryFn: () => unwrap(api.GET('/api/auth/phone')) })
}

/** The member's login devices; paired phones have the method `pairing`. */
export function useDevices() {
  return useQuery({ queryKey: ['auth-sessions'], queryFn: () => unwrap(api.GET('/api/auth/sessions')), refetchInterval: 15_000 })
}

export function useRefreshPhone() {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: ['phone-info'] }),
      client.invalidateQueries({ queryKey: ['auth-sessions'] }),
    ])
}

export function createPairingCode(): Promise<PairingCode> {
  return unwrap(api.POST('/api/auth/pairing-codes'))
}

export function setPhoneAccess(enabled: boolean, port: number): Promise<PhoneAccess> {
  return unwrap(api.PUT('/api/admin/phone-access', { body: { enabled, port } }))
}

export function signOutDevice(sessionId: string): Promise<void> {
  return unwrap(api.DELETE('/api/auth/sessions/{session_id}', { params: { path: { session_id: sessionId } } }))
}
