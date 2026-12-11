import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, toApiError, unwrap, type Schemas } from '@/shared/api/client'

export type Account = Schemas['AccountOut']
export type AccountIn = Schemas['AccountIn']
export type AccountUpdate = Schemas['AccountUpdate']
export type AccountStatus = Schemas['AccountStatus']
export type Environment = Schemas['EnvironmentOut']
export type EnvironmentUpdate = Schemas['EnvironmentUpdate']
export type Proxy = Schemas['ProxyOut']
export type ProxyIn = Schemas['ProxyIn']
export type ProxyImportResult = Schemas['ProxyImportResult']
export type BatchChange = Schemas['AccountBatch']['change']
export type BatchResult = Schemas['AccountBatchResult']
export type AccountImportRow = Schemas['AccountImportRow']
export type AccountImportResult = Schemas['AccountImportResult']
export type Runner = Schemas['RunnerOut']
export type RunnerCreated = Schemas['RunnerCreated']
export type BrowserSession = Schemas['BrowserSessionOut']
export type InputAction = Schemas['InputAction']

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

export const STATUS_TONE: Record<AccountStatus, 'success' | 'default' | 'warning' | 'error'> = {
  active: 'success',
  logged_out: 'default',
  needs_verification: 'warning',
  disabled: 'error',
}

export const LEASE_LABELS: Record<Schemas['LeaseHolder'], string> = {
  job: '发布中',
  login: '登录中',
  takeover: '接管中',
  check: '检查登录',
}

export const SESSION_LABELS: Record<Schemas['SessionKind'], string> = {
  login: '登录账号',
  takeover: '接管浏览器',
  finish: '手动完成发布',
  check: '检查登录',
}

// ---------------------------------------------------------------- accounts

export function useAccounts(workspaceId: MaybeRefOrGetter<string>, filter: MaybeRefOrGetter<{ platform?: string | null; usable?: boolean }> = {}) {
  return useQuery({
    queryKey: computed(() => ['accounts', toValue(workspaceId), toValue(filter)]),
    queryFn: () => {
      const f = toValue(filter)
      return unwrap(
        api.GET('/api/workspaces/{workspace_id}/accounts', {
          params: { path: ws(toValue(workspaceId)), query: { platform: f.platform || undefined, usable: f.usable || undefined } },
        }),
      )
    },
    refetchInterval: 10000,
  })
}

export function useRefreshAccounts() {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: ['accounts'] }),
      client.invalidateQueries({ queryKey: ['runners'] }),
      client.invalidateQueries({ queryKey: ['proxies'] }),
      client.invalidateQueries({ queryKey: ['account-activity'] }),
    ])
}

const accountPath = (workspaceId: string, accountId: string) => ({ path: { ...ws(workspaceId), account_id: accountId } })

export function createAccount(workspaceId: string, body: AccountIn) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/accounts', { params: { path: ws(workspaceId) }, body }))
}

export function updateAccount(workspaceId: string, accountId: string, body: AccountUpdate) {
  return unwrap(api.PATCH('/api/workspaces/{workspace_id}/accounts/{account_id}', { params: accountPath(workspaceId, accountId), body }))
}

export function deleteAccount(workspaceId: string, accountId: string) {
  return unwrap(api.DELETE('/api/workspaces/{workspace_id}/accounts/{account_id}', { params: accountPath(workspaceId, accountId) }))
}

export function setGrants(workspaceId: string, accountId: string, userIds: string[]) {
  return unwrap(
    api.PUT('/api/workspaces/{workspace_id}/accounts/{account_id}/grants', {
      params: accountPath(workspaceId, accountId),
      body: { user_ids: userIds },
    }),
  )
}

export function updateEnvironment(workspaceId: string, accountId: string, body: EnvironmentUpdate) {
  return unwrap(
    api.PUT('/api/workspaces/{workspace_id}/accounts/{account_id}/environment', { params: accountPath(workspaceId, accountId), body }),
  )
}

export function pauseAccount(workspaceId: string, accountId: string, reason = '') {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/pause', { params: accountPath(workspaceId, accountId), body: { reason } }),
  )
}

export function resumeAccount(workspaceId: string, accountId: string) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/resume', { params: accountPath(workspaceId, accountId) }))
}

export function confirmExit(workspaceId: string, accountId: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/confirm-exit', { params: accountPath(workspaceId, accountId) }),
  )
}

/** Add many accounts at once; those already there, repeated or refused are skipped with a reason
 * and the row number they were sent with. */
export function importAccounts(workspaceId: string, accounts: AccountImportRow[]) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/import', { params: { path: ws(workspaceId) }, body: { accounts } }))
}

/** One change to several accounts; each is changed or skipped with a reason. */
export function batchAccounts(workspaceId: string, accountIds: string[], change: BatchChange) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/accounts/batch', {
      params: { path: ws(workspaceId) },
      body: { account_ids: accountIds, change },
    }),
  )
}

/** What happened to one account, newest first. Admins and the members it is granted to may read it. */
export function useAccountActivity(
  workspaceId: MaybeRefOrGetter<string>,
  accountId: MaybeRefOrGetter<string | null>,
  limit: MaybeRefOrGetter<number>,
) {
  return useQuery({
    queryKey: computed(() => ['account-activity', toValue(workspaceId), toValue(accountId), toValue(limit)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/accounts/{account_id}/activity', {
          params: { ...accountPath(toValue(workspaceId), toValue(accountId)!), query: { limit: toValue(limit) } },
        }),
      ),
    enabled: computed(() => !!toValue(accountId)),
    placeholderData: keepPreviousData,
    refetchInterval: 15000,
  })
}

// ---------------------------------------------------------------- browser sessions

/** Open the account's browser to log in or take over, or (``check``) look in the background whether it is
 * still signed in. A check ends on its own; poll the session for its result. */
export function startSession(workspaceId: string, accountId: string, kind: 'login' | 'takeover' | 'check') {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/sessions', {
      params: accountPath(workspaceId, accountId),
      body: { kind },
    }),
  )
}

const sessionPath = (workspaceId: string, sessionId: string) => ({ path: { ...ws(workspaceId), session_id: sessionId } })

export function getSession(workspaceId: string, sessionId: string) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/browser-sessions/{session_id}', { params: sessionPath(workspaceId, sessionId) }))
}

export function closeSession(workspaceId: string, sessionId: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/browser-sessions/{session_id}/close', { params: sessionPath(workspaceId, sessionId) }),
  )
}

export function sendInput(workspaceId: string, sessionId: string, actions: InputAction[]) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/browser-sessions/{session_id}/input', {
      params: sessionPath(workspaceId, sessionId),
      body: { actions },
    }),
  )
}

/** The newest frame after `after`, or null when there is none yet. Plain fetch: the body is a JPEG. */
export async function fetchFrame(workspaceId: string, sessionId: string, after: number): Promise<{ blob: Blob; seq: number } | null> {
  const response = await fetch(`/api/workspaces/${workspaceId}/browser-sessions/${sessionId}/frame?after=${after}`, {
    credentials: 'same-origin',
    cache: 'no-store',
  })
  if (response.status === 204) return null
  if (!response.ok) throw toApiError(response.status, await response.json().catch(() => undefined))
  return { blob: await response.blob(), seq: Number(response.headers.get('X-Frame-Seq') ?? 0) }
}

// ---------------------------------------------------------------- proxies

export function useProxies(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['proxies', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/proxies', { params: { path: ws(toValue(workspaceId)) } })),
    enabled: computed(() => toValue(enabled)),
  })
}

const proxyPath = (workspaceId: string, proxyId: string) => ({ path: { ...ws(workspaceId), proxy_id: proxyId } })

export function createProxy(workspaceId: string, body: ProxyIn) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/proxies', { params: { path: ws(workspaceId) }, body }))
}

export function importProxies(workspaceId: string, proxies: ProxyIn[]) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/proxies/import', { params: { path: ws(workspaceId) }, body: { proxies } }))
}

export function updateProxy(workspaceId: string, proxyId: string, body: ProxyIn) {
  return unwrap(api.PUT('/api/workspaces/{workspace_id}/proxies/{proxy_id}', { params: proxyPath(workspaceId, proxyId), body }))
}

export function deleteProxy(workspaceId: string, proxyId: string) {
  return unwrap(api.DELETE('/api/workspaces/{workspace_id}/proxies/{proxy_id}', { params: proxyPath(workspaceId, proxyId) }))
}

export function checkProxy(workspaceId: string, proxyId: string) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/proxies/{proxy_id}/check', { params: proxyPath(workspaceId, proxyId) }))
}

// ---------------------------------------------------------------- runners

export function useRunners(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['runners', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/runners', { params: { path: ws(toValue(workspaceId)) } })),
    enabled: computed(() => toValue(enabled)),
    refetchInterval: 15000,
  })
}

const runnerPath = (workspaceId: string, runnerId: string) => ({ path: { ...ws(workspaceId), runner_id: runnerId } })

export function createRunner(workspaceId: string, name: string) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/runners', { params: { path: ws(workspaceId) }, body: { name } }))
}

export function renameRunner(workspaceId: string, runnerId: string, name: string) {
  return unwrap(api.PATCH('/api/workspaces/{workspace_id}/runners/{runner_id}', { params: runnerPath(workspaceId, runnerId), body: { name } }))
}

export function resetRunnerToken(workspaceId: string, runnerId: string) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/runners/{runner_id}/token', { params: runnerPath(workspaceId, runnerId) }))
}

export function deleteRunner(workspaceId: string, runnerId: string) {
  return unwrap(api.DELETE('/api/workspaces/{workspace_id}/runners/{runner_id}', { params: runnerPath(workspaceId, runnerId) }))
}
