import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'
import { inWorkspace, useWorkspaceId } from '@/shared/api/workspace'

export type Usage = Schemas['UsageOut']
export type UsageRow = Schemas['UsageRow']
export type UsagePoint = Schemas['UsagePoint']
export type TokenCount = Schemas['TokenCount']
export type Days = 1 | 7 | 30

/** Days are split where the reader is, not where the server is. */
export const timeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone

export function useUsage(days: Readonly<Ref<Days>>, accountId?: Readonly<Ref<string | undefined>>) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['usage', workspaceId, days, accountId ?? null],
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/usage', {
          params: { ...inWorkspace(workspaceId.value), query: { days: String(days.value) as `${Days}`, account_id: accountId?.value, tz: timeZone() } },
        }),
      ),
    enabled: computed(() => !accountId || !!accountId.value),
    placeholderData: accountId ? undefined : keepPreviousData,
    refetchInterval: 60_000,
  })
}

/** Tokens each member used this month. */
export function useMemberUsage() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: ['usage-members', workspaceId],
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/usage/members', { params: inWorkspace(workspaceId.value) })),
  })
}

export function exportUrl(workspaceId: string, days: Days): string {
  return `/api/workspaces/${workspaceId}/usage/export?days=${days}&tz=${encodeURIComponent(timeZone())}`
}
