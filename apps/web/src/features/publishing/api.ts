import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type Job = Schemas['JobOut']
export type JobDetail = Schemas['JobDetail']
export type JobStatus = Schemas['JobStatus']
export type JobCounts = Schemas['JobCounts']
export type PublishSummary = Schemas['PublishSummary']
export type PublishIn = Schemas['PublishIn']
export type PublishMode = Schemas['PublishMode']
export type Confirmation = Schemas['Confirmation']
export type PlatformPause = Schemas['PlatformPauseOut']

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

/** Status groups the queue page filters by, in the order a member works through them. */
export const STATUS_VIEWS = [
  { key: 'attention', label: '需要处理', statuses: [] as JobStatus[], attention: true },
  { key: 'active', label: '排队与定时', statuses: ['queued', 'scheduled', 'running'] as JobStatus[] },
  { key: 'done', label: '已发布', statuses: ['succeeded'] as JobStatus[] },
  { key: 'stopped', label: '失败与取消', statuses: ['failed', 'cancelled'] as JobStatus[] },
  { key: 'all', label: '全部', statuses: [] as JobStatus[] },
] as const

export type StatusView = (typeof STATUS_VIEWS)[number]['key']

export const STATUS_TONE: Record<JobStatus, 'default' | 'info' | 'success' | 'warning' | 'error'> = {
  scheduled: 'info',
  queued: 'default',
  running: 'info',
  awaiting_confirmation: 'warning',
  succeeded: 'success',
  failed: 'error',
  cancelled: 'default',
}

export interface JobFilter {
  view?: StatusView
  platform?: string | null
  accountId?: string | null
  workId?: string | null
  q?: string
  since?: string | null
  until?: string | null
  order?: 'recent' | 'upcoming'
  limit?: number
  offset?: number
}

function jobQuery(filter: JobFilter) {
  const view = STATUS_VIEWS.find((v) => v.key === (filter.view ?? 'all'))!
  return {
    status: view.statuses.length ? [...view.statuses] : undefined,
    attention: 'attention' in view ? view.attention : undefined,
    platform: filter.platform || undefined,
    account_id: filter.accountId || undefined,
    work_id: filter.workId || undefined,
    q: filter.q?.trim() || undefined,
    since: filter.since || undefined,
    until: filter.until || undefined,
    order: filter.order,
    limit: filter.limit ?? 50,
    offset: filter.offset ?? 0,
  }
}

export function fetchJobs(workspaceId: string, filter: JobFilter) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/publish/jobs', { params: { path: ws(workspaceId), query: jobQuery(filter) } }))
}

/** Jobs refresh every few seconds while any of them is moving. */
export function useJobs(workspaceId: MaybeRefOrGetter<string>, filter: MaybeRefOrGetter<JobFilter>) {
  return useQuery({
    queryKey: computed(() => ['publish-jobs', toValue(workspaceId), toValue(filter)]),
    queryFn: () => fetchJobs(toValue(workspaceId), toValue(filter)),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.items.some((j) => j.status === 'running' || j.status === 'queued') ? 3000 : 15000),
  })
}

export function useJob(workspaceId: MaybeRefOrGetter<string>, jobId: MaybeRefOrGetter<string | null>) {
  return useQuery({
    queryKey: computed(() => ['publish-job', toValue(workspaceId), toValue(jobId)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/publish/jobs/{job_id}', {
          params: { path: { ...ws(toValue(workspaceId)), job_id: toValue(jobId)! } },
        }),
      ),
    enabled: computed(() => !!toValue(jobId)),
    refetchInterval: (query) => (query.state.data && ['running', 'queued'].includes(query.state.data.status) ? 2000 : false),
  })
}

export function fetchSummary(workspaceId: string) {
  return unwrap(api.GET('/api/workspaces/{workspace_id}/publish/summary', { params: { path: ws(workspaceId) } }))
}

export function useSummary(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['publish-summary', toValue(workspaceId)]),
    queryFn: () => fetchSummary(toValue(workspaceId)),
    refetchInterval: 15000,
  })
}

/** Refresh everything that shows jobs after a change. */
export function useRefreshJobs() {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: ['publish-jobs'] }),
      client.invalidateQueries({ queryKey: ['publish-job'] }),
      client.invalidateQueries({ queryKey: ['publish-summary'] }),
      client.invalidateQueries({ queryKey: ['platform-pauses'] }),
      client.invalidateQueries({ queryKey: ['accounts'] }),
    ])
}

/** Platforms whose publishing queue is paused in the workspace (by an admin, or after its page changed). */
export function usePlatformPauses(workspaceId: MaybeRefOrGetter<string>, enabled: MaybeRefOrGetter<boolean> = true) {
  return useQuery({
    queryKey: computed(() => ['platform-pauses', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/publish/pauses', { params: { path: ws(toValue(workspaceId)) } })),
    enabled: computed(() => toValue(enabled)),
    refetchInterval: 30000,
  })
}

const pausePath = (workspaceId: string, platform: string) => ({ path: { ...ws(workspaceId), platform } })

export function pausePlatform(workspaceId: string, platform: string, reason = '') {
  return unwrap(api.PUT('/api/workspaces/{workspace_id}/publish/pauses/{platform}', { params: pausePath(workspaceId, platform), body: { reason } }))
}

export function resumePlatform(workspaceId: string, platform: string) {
  return unwrap(api.DELETE('/api/workspaces/{workspace_id}/publish/pauses/{platform}', { params: pausePath(workspaceId, platform) }))
}

export function publish(workspaceId: string, body: PublishIn) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/publish', { params: { path: ws(workspaceId) }, body }))
}

/** The compliance warnings to confirm before publishing these versions to these accounts. */
export function checkPublish(workspaceId: string, body: Schemas['PublishCheckIn']) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/publish/check', { params: { path: ws(workspaceId) }, body }))
}

const jobPath = (workspaceId: string, jobId: string) => ({ path: { ...ws(workspaceId), job_id: jobId } })

export function cancelJob(workspaceId: string, jobId: string) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/publish/jobs/{job_id}/cancel', { params: jobPath(workspaceId, jobId) }))
}

export function retryJob(workspaceId: string, jobId: string, reviewedAttempt?: number) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/publish/jobs/{job_id}/retry', {
      params: jobPath(workspaceId, jobId),
      body: { reviewed_attempt: reviewedAttempt ?? null },
    }),
  )
}

export function confirmJob(workspaceId: string, jobId: string, published: boolean, reviewedAttempt: number, url?: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/publish/jobs/{job_id}/confirm', {
      params: jobPath(workspaceId, jobId),
      body: { published, url: url?.trim() || null, reviewed_attempt: reviewedAttempt },
    }),
  )
}

export function rescheduleJob(workspaceId: string, jobId: string, scheduledAt: string | null) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/publish/jobs/{job_id}/reschedule', {
      params: jobPath(workspaceId, jobId),
      body: { scheduled_at: scheduledAt },
    }),
  )
}

export function finishByHand(workspaceId: string, jobId: string) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/publish/jobs/{job_id}/finish', { params: jobPath(workspaceId, jobId) }))
}
