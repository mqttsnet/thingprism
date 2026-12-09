import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type Insights = Schemas['InsightsOut']
export type WorkInsight = Schemas['WorkInsight']
export type AccountInsight = Schemas['AccountInsight']
export type DayCount = Schemas['DayCount']

export interface InsightsFilter {
  days: number
  platform: string | null
  accountId: string | null
}

/** Periods offered on the page, in days including today. */
export const PERIODS = [
  { days: 7, label: '近 7 天' },
  { days: 30, label: '近 30 天' },
  { days: 90, label: '近 90 天' },
] as const

export function fetchInsights(workspaceId: string, filter: InsightsFilter) {
  return unwrap(
    api.GET('/api/workspaces/{workspace_id}/insights', {
      params: {
        path: { workspace_id: workspaceId },
        query: {
          days: filter.days,
          platform: filter.platform || undefined,
          account_id: filter.accountId || undefined,
          // Days are counted in the browser's time zone.
          tz_offset: -new Date().getTimezoneOffset(),
        },
      },
    }),
  )
}

export function useInsights(workspaceId: MaybeRefOrGetter<string>, filter: MaybeRefOrGetter<InsightsFilter>) {
  return useQuery({
    queryKey: computed(() => ['insights', toValue(workspaceId), toValue(filter)]),
    queryFn: () => fetchInsights(toValue(workspaceId), toValue(filter)),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  })
}

/** Every day of the period, oldest first, as YYYY-MM-DD in the browser's time zone. */
export function periodDays(days: number, today: Date = new Date()): string[] {
  const out: string[] = []
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i)
    out.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`)
  }
  return out
}
