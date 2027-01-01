import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'
import { remember } from '@/shared/lib/remember'

import { shareAddress } from './state'
import { ownVendor } from './vendors'

/** One account at one vendor, with a login for each use it was signed in to. */
export type Account = Schemas['AccountOut']
export type Login = Schemas['AccountLoginOut']
export type AccountUpdate = Schemas['AccountUpdate']
export type AccountBatch = Schemas['AccountBatch']
export type AccountSettings = Schemas['AccountSettingsIO']
export type LoginMethod = Schemas['SignInCreate']['method']
export type SignIn = Schemas['SignInOut']
export type SignInCreate = Schemas['SignInCreate']
export type QuotaWindow = Schemas['QuotaWindow']

/** Quotas are read by the server on its own schedule; the page looks for news this often. */
const REFRESH_MS = 30_000

export async function fetchAccounts(workspaceId: string) {
  const accounts = await unwrap(api.GET('/api/workspaces/{workspace_id}/accounts', { params: inWorkspace(workspaceId) }))
  return accounts.map((account) => ownVendor(account, account.provider))
}

/** By the account's own id and by that of each login: pools and windows name a login. */
const accountsById = remember(
  (accounts: readonly Account[] | undefined): ReadonlyMap<string, Account> =>
    new Map((accounts ?? []).flatMap((a) => [[a.id, a] as const, ...a.logins.map((l) => [l.account_id, a] as const)])),
)

export function useAccounts() {
  const workspaceId = useWorkspaceId()
  const query = useQuery({
    queryKey: ['accounts', workspaceId],
    queryFn: () => fetchAccounts(workspaceId.value),
    refetchInterval: REFRESH_MS,
  })
  const byId = computed(() => accountsById(query.data.value))
  /** Of which accounts the address alone does not say who they are. */
  const shared = computed(() => shareAddress(query.data.value))
  return { ...query, byId, shared }
}

/** Whether an API key's service lists its models, and the names somebody has typed. ``null``: not asked. */
export function useAccountModels(accountId: MaybeRefOrGetter<string | null>) {
  const workspaceId = useWorkspaceId()
  const id = computed(() => toValue(accountId))
  return useQuery({
    queryKey: ['account-models', workspaceId, id],
    queryFn: () =>
      unwrap(api.GET('/api/workspaces/{workspace_id}/accounts/{account_id}/models', { params: inWorkspace(workspaceId.value, { account_id: id.value! }) })),
    enabled: () => id.value !== null,
  })
}

export function useAccountSettings() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['account-settings', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/account-settings', { params: inWorkspace(workspaceId.value) })),
  })
}

export function useAccountApi() {
  const workspaceId = useWorkspaceId()
  const client = useQueryClient()
  const here = () => ({ params: inWorkspace(workspaceId.value) })
  const at = (accountId: string) => ({ params: inWorkspace(workspaceId.value, { account_id: accountId }) })
  const signIn = (id: string) => ({ params: inWorkspace(workspaceId.value, { sign_in_id: id }) })

  /** Look again at everything that shows accounts or counts them. */
  function changed() {
    for (const key of ['accounts', 'pools', 'proxies', 'devices', 'instances', 'gateway-models', 'account-models']) void client.invalidateQueries({ queryKey: [key] })
  }

  async function after<T>(work: Promise<T>): Promise<T> {
    const result = await work
    changed()
    return result
  }

  return {
    changed,
    update: (id: string, body: AccountUpdate) =>
      after(unwrap(api.PATCH('/api/workspaces/{workspace_id}/accounts/{account_id}', { ...at(id), body }))),
    batch: (body: AccountBatch) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/batch', { ...here(), body }))),
    refresh: (id: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/refresh', at(id)))),
    useReset: (id: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/use-reset', at(id)))),
    wake: (id: string, model?: string) =>
      after(
        unwrap(
          api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/wake', {
            params: { ...at(id).params, ...(model ? { query: { model } } : {}) },
          }),
        ),
      ),
    makeDefault: (id: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/default', at(id)))),
    importKeys: (text: string) =>
      after(unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/import', { ...here(), body: { text } }))),
    /** What adding a key from a link would mean. Nothing is kept. */
    readOffer: (body: Schemas['KeyOfferIn']) => unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/offer', { ...here(), body })),
    /** What CC Switch has on a computer of one's own. The keys stay there. */
    lookIntoCcSwitch: (deviceId: string) =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/accounts/cc-switch/{device_id}', { params: inWorkspace(workspaceId.value, { device_id: deviceId }) }),
      ),
    takeFromCcSwitch: (deviceId: string, rows: string[]) =>
      after(
        unwrap(
          api.POST('/api/workspaces/{workspace_id}/accounts/cc-switch/{device_id}', {
            params: inWorkspace(workspaceId.value, { device_id: deviceId }),
            body: { rows },
          }),
        ),
      ).finally(() => void client.invalidateQueries({ queryKey: ['cc-switch'] })),
    saveSettings: async (body: AccountSettings) => {
      const saved = await unwrap(api.PUT('/api/workspaces/{workspace_id}/account-settings', { ...here(), body }))
      client.setQueryData(['account-settings', workspaceId.value], saved)
    },
    setOtp: (id: string, secret: string) =>
      after(unwrap(api.PUT('/api/workspaces/{workspace_id}/accounts/{account_id}/otp', { ...at(id), body: { secret } }))),
    removeOtp: (id: string) =>
      after(unwrap(api.DELETE('/api/workspaces/{workspace_id}/accounts/{account_id}/otp', at(id)))),
    otpCode: (id: string) => unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/otp/code', at(id))),

    /**
     * Take accounts out of every list without telling the server yet, and answer how to put them
     * back. The removal itself waits until it can no longer be taken back.
     */
    hide: (ids: readonly string[]) => {
      const key = ['accounts', workspaceId.value]
      const before = client.getQueryData<Account[]>(key)
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<Account[]>(key, (list) => list?.filter((a) => !ids.includes(a.id)))
      return () => client.setQueryData(key, before)
    },

    startSignIn: (body: SignInCreate) =>
      unwrap(api.POST('/api/workspaces/{workspace_id}/sign-ins', { ...here(), body })),
    signIn: (id: string) => unwrap(api.GET('/api/workspaces/{workspace_id}/sign-ins/{sign_in_id}', signIn(id))),
    pasteSignIn: (id: string, text: string) =>
      unwrap(api.POST('/api/workspaces/{workspace_id}/sign-ins/{sign_in_id}/paste', { ...signIn(id), body: { text } })),
    /** `leaving`: the page is about to close; the request goes out all the same. */
    cancelSignIn: (id: string, leaving = false) =>
      unwrap(api.DELETE('/api/workspaces/{workspace_id}/sign-ins/{sign_in_id}', { ...signIn(id), keepalive: leaving })),
    existingSignIns: () => unwrap(api.GET('/api/workspaces/{workspace_id}/sign-ins/existing', here())),
    exportUrl: () => `/api/workspaces/${workspaceId.value}/accounts/export`,
  }
}
