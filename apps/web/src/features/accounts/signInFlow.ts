import { defineStore } from 'pinia'
import { shallowRef } from 'vue'

import type { Account } from './api'
import type { Use } from './vendors'

/**
 * Signing in can start on any page (add an account, a login that expired, the first time an account
 * is used for something new). They all open the same sheet, mounted once in the frame (./shell.ts).
 */
export type SignInRequest =
  /** A new account; `vendorId` skips the choice of vendor, `offer` is an API key that a link has brought. */
  | { kind: 'add'; vendorId?: string; use?: Use; offer?: OfferedKey }
  /** One of an account's logins again, or its first login for a use. */
  | { kind: 'login'; account: Account; use: Use }
  /** A seat of a subscription the company bought: its first sign-in, by the person who got it. */
  | { kind: 'seat'; providerId: string; seatId: string; name: string }

/** What is filled in for an offered key. Where it goes is settled: a key is for the address it came with. */
export interface OfferedKey {
  name: string
  models: string[]
  key: string
  host: string
  provider: string
  baseUrl: string
  options: Record<string, string>
}

export const useSignInFlow = defineStore('sign-in-flow', () => {
  const request = shallowRef<SignInRequest | null>(null)
  let onDone: ((accountId: string) => void) | undefined

  /** `done` runs with the login's account id once it worked. */
  function open(next: SignInRequest, done?: (accountId: string) => void) {
    onDone = done
    request.value = next
  }

  function finish(accountId: string) {
    const done = onDone
    onDone = undefined
    done?.(accountId)
  }

  function close() {
    onDone = undefined
    request.value = null
  }

  return { request, open, finish, close }
})
