import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type OfficialApp = Schemas['OfficialAppOut']
export type ChannelSettings = Schemas['ChannelSettingsOut']
export type Connection = Schemas['ConnectionOut']

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })
const account = (workspaceId: string, accountId: string) => ({ path: { workspace_id: workspaceId, account_id: accountId } })

/** The callback every developer app must list, from the public address or this browser's address. */
export function redirectUri(settings: ChannelSettings | undefined): string {
  return settings?.redirect_uri ?? `${window.location.origin}/api/channels/callback`
}

export function useOfficialApps(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['official-apps', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/channels/apps', { params: { path: ws(toValue(workspaceId)) } })),
    enabled: computed(() => toValue(enabled)),
  })
}

export function useChannelSettings(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['channel-settings', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/channels/settings', { params: { path: ws(toValue(workspaceId)) } })),
  })
}

export function useConnections(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['connections', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/channels/connections', { params: { path: ws(toValue(workspaceId)) } })),
    enabled: computed(() => toValue(enabled)),
  })
}

export function useRefreshConnections() {
  const client = useQueryClient()
  return () => client.invalidateQueries({ queryKey: ['connections'] })
}

export function saveOfficialApp(workspaceId: string, platform: string, body: Schemas['OfficialAppIn']) {
  return unwrap(
    api.PUT('/api/workspaces/{workspace_id}/channels/apps/{platform}', { params: { path: { ...ws(workspaceId), platform } }, body }),
  )
}

export function deleteOfficialApp(workspaceId: string, platform: string) {
  return unwrap(api.DELETE('/api/workspaces/{workspace_id}/channels/apps/{platform}', { params: { path: { ...ws(workspaceId), platform } } }))
}

export function saveChannelSettings(workspaceId: string, body: Schemas['ChannelSettingsIn']) {
  return unwrap(api.PUT('/api/workspaces/{workspace_id}/channels/settings', { params: { path: ws(workspaceId) }, body }))
}

/** Where to send the browser to authorize the account on its platform. */
export async function startConnect(workspaceId: string, accountId: string): Promise<string> {
  const started = await unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/connect', { params: account(workspaceId, accountId) }))
  return started.url
}

export function connectWithPassword(workspaceId: string, accountId: string, body: Schemas['PasswordConnectIn']) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/accounts/{account_id}/connect/password', { params: account(workspaceId, accountId), body }))
}

export function chooseTarget(workspaceId: string, accountId: string, targetId: string) {
  return unwrap(
    api.PUT('/api/workspaces/{workspace_id}/accounts/{account_id}/connection/target', {
      params: account(workspaceId, accountId),
      body: { target_id: targetId },
    }),
  )
}

export function disconnect(workspaceId: string, accountId: string) {
  return unwrap(api.DELETE('/api/workspaces/{workspace_id}/accounts/{account_id}/connection', { params: account(workspaceId, accountId) }))
}

/** An official-API account's authorization, as the account pages show it. */
export interface ChannelInfo {
  /** The platform's name for the authorized account, or null before authorizing. */
  as: string | null
  /** What a target is called on this platform (主页, 画板), or null when posts go to the account itself. */
  targets: string | null
  target: string | null
  /** What is still missing before it can publish, in words. */
  gap: string | null
  /** The last token refresh failed with this, if it did. */
  problem: string | null
  connection: Connection | null
}

export function channelInfo(connection: Connection | undefined, app: OfficialApp | undefined): ChannelInfo {
  const targets = app?.targets ?? null
  const target = connection?.target_id ? (connection.targets.find((t) => t.id === connection.target_id)?.name ?? null) : null
  return {
    as: connection?.name ?? null,
    targets,
    target,
    gap: connection && targets && !target ? `还没有选择发布到哪个${targets}` : null,
    problem: connection?.refresh_error ?? null,
    connection: connection ?? null,
  }
}
