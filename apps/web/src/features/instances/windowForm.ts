import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'

import type { Instance } from './api'

/** What a window runs with: one account, or whichever account a pool picks. */
export interface Binding {
  kind: 'account' | 'pool'
  id: string
}

export const bindingOf = (instance: Pick<Instance, 'account_id' | 'pool_id'>): Binding | null =>
  instance.pool_id ? { kind: 'pool', id: instance.pool_id } : instance.account_id ? { kind: 'account', id: instance.account_id } : null

export const sameBinding = (a: Binding | null, b: Binding | null) => a?.kind === b?.kind && a?.id === b?.id

/** A window's settings, for a new one (perhaps with something chosen already) or an existing one. */
export type WindowRequest = { kind: 'new'; provider?: string; binding?: Binding; deviceId?: string } | { kind: 'edit'; instance: Instance }

/** Opens the sheet of ./components/WindowSheet.vue from any page; it is mounted once in the frame. */
export const useWindowForm = defineStore('window-form', () => {
  const request = shallowRef<WindowRequest | null>(null)
  /** The window whose account is being changed. */
  const switching = ref<string | null>(null)
  return {
    request,
    switching,
    create: (provider?: string, binding?: Binding) => (request.value = { kind: 'new', provider, binding }),
    createOn: (deviceId: string) => (request.value = { kind: 'new', deviceId }),
    edit: (instance: Instance) => (request.value = { kind: 'edit', instance }),
    close: () => (request.value = null),
  }
})
