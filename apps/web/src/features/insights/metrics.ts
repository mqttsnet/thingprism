import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

/**
 * 平台数据: what a post did on the platform (views, likes…). Every value carries its source —
 * the platform's official API, a table a member imported, or a number typed in — and when it was
 * observed. A metric without a value is 未接入: never estimated, never shown as zero.
 */
export type Metric = Schemas['Metric']
export type MetricSource = Schemas['Source']
export type MetricSum = Schemas['MetricSum']
export type MetricPoint = Schemas['MetricPoint']
export type MetricValues = Schemas['MetricValues']
export type JobMetrics = Schemas['JobMetrics']
export type MetricImportRow = Schemas['ImportRow']
export type MetricImportResult = Schemas['ImportResult']
export type MetricRowResult = Schemas['ImportRowResult']
export type PostBrief = Schemas['PostBrief']

export const METRICS: { key: Metric; label: string }[] = [
  { key: 'views', label: '阅读/播放' },
  { key: 'likes', label: '点赞' },
  { key: 'comments', label: '评论' },
  { key: 'shares', label: '分享' },
  { key: 'saves', label: '收藏' },
]

export const METRIC_LABELS = Object.fromEntries(METRICS.map((m) => [m.key, m.label])) as Record<Metric, string>

export const SOURCE_LABELS: Record<MetricSource, string> = { official: '官方接口', import: '导入', manual: '手填' }

export const NOT_CONNECTED = '未接入'

const pad = (n: number) => String(n).padStart(2, '0')

/** "12-08", with the year when it is not this year. */
export function shortDate(value: string | Date, now: Date = new Date()): string {
  const d = typeof value === 'string' ? new Date(value) : value
  const day = `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  return d.getFullYear() === now.getFullYear() ? day : `${d.getFullYear()}-${day}`
}

/** "12-08 17:20", with the year when it is not this year. */
export function shortDateTime(value: string | Date, now: Date = new Date()): string {
  const d = typeof value === 'string' ? new Date(value) : value
  return `${shortDate(d, now)} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** "刚刚", "12 分钟前", "2 小时前", "3 天前", then the date. */
export function ago(value: string | Date, now: Date = new Date()): string {
  const d = typeof value === 'string' ? new Date(value) : value
  const minutes = Math.floor((now.getTime() - d.getTime()) / 60_000)
  if (minutes < 1) return '刚刚'
  if (minutes < 60) return `${minutes} 分钟前`
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} 小时前`
  if (minutes < 7 * 24 * 60) return `${Math.floor(minutes / (24 * 60))} 天前`
  return shortDate(d, now)
}

/**
 * Where values came from and when: 「官方接口 · 2 小时前」 for values the server keeps reading,
 * 「导入 · 12-08」 and 「手填 · 12-08」 for values a member brought in on a day.
 */
export function sourceLabel(sources: MetricSource[], observedAt: string | null | undefined, now: Date = new Date()): string {
  if (!sources.length || !observedAt) return NOT_CONNECTED
  const names = METRIC_SOURCE_ORDER.filter((s) => sources.includes(s)).map((s) => SOURCE_LABELS[s])
  const official = sources.length === 1 && sources[0] === 'official'
  return `${names.join('、')} · ${official ? ago(observedAt, now) : shortDate(observedAt, now)}`
}

const METRIC_SOURCE_ORDER: MetricSource[] = ['official', 'import', 'manual']

/** 1234 → "1,234"; 123456 → "12.3 万", as platforms show counts. The exact value goes in a title. */
export function formatCount(value: number): string {
  if (value >= 100_000_000) return `${trim(value / 100_000_000)} 亿`
  if (value >= 100_000) return `${trim(value / 10_000)} 万`
  return value.toLocaleString('zh-CN')
}

const trim = (n: number) => (Math.floor(n * 10) / 10).toFixed(1).replace(/\.0$/, '')

/** The sum of one metric, by key, from a list of sums. */
export function sumOf(sums: MetricSum[] | undefined, metric: Metric): MetricSum | undefined {
  return sums?.find((s) => s.metric === metric)
}

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

export function useJobMetrics(workspaceId: MaybeRefOrGetter<string>, jobId: MaybeRefOrGetter<string | null>) {
  return useQuery({
    queryKey: computed(() => ['job-metrics', toValue(workspaceId), toValue(jobId)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/publish/jobs/{job_id}/metrics', {
          params: { path: { ...ws(toValue(workspaceId)), job_id: toValue(jobId)! } },
        }),
      ),
    enabled: computed(() => !!toValue(jobId)),
  })
}

/** After writing values: the job's numbers and the 复盘 sums change. */
export function useRefreshMetrics() {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: ['job-metrics'] }),
      client.invalidateQueries({ queryKey: ['insights'] }),
    ])
}

export function enterMetrics(workspaceId: string, jobId: string, values: MetricValues, observedAt: string | null) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/publish/jobs/{job_id}/metrics', {
      params: { path: { ...ws(workspaceId), job_id: jobId } },
      body: { values, observed_at: observedAt },
    }),
  )
}

export function refreshMetrics(workspaceId: string, jobId: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/publish/jobs/{job_id}/metrics/refresh', {
      params: { path: { ...ws(workspaceId), job_id: jobId } },
    }),
  )
}

export function importMetrics(workspaceId: string, rows: MetricImportRow[], dryRun: boolean) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/metrics/import', {
      params: { path: ws(workspaceId) },
      body: { rows, dry_run: dryRun },
    }),
  )
}
