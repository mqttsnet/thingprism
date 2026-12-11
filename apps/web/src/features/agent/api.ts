import { useQuery } from '@tanstack/vue-query'
import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import { api, unwrap, type Schemas } from '@/shared/api/client'

export type TaskSummary = Schemas['TaskSummary']
export type TaskDetail = Schemas['TaskDetail']
export type TaskStatus = Schemas['TaskStatus']
export type Step = Schemas['StepOut']
export type Mention = Schemas['Mention']
export type Template = Schemas['TemplateOut']
export type ToolInfo = Schemas['ToolInfo']
export type Schedule = Schemas['ScheduleOut']
export type ScheduleIn = Schemas['ScheduleIn']
export type Approval = Schemas['Approval']
export type Repeat = Schemas['Repeat']
export type AccessToken = Schemas['TokenOut']
export type AccessTokenCreated = Schemas['TokenCreated']
export type Access = Schemas['Access']

const ws = (workspaceId: string) => ({ workspace_id: workspaceId })

export const ACTIVE: readonly TaskStatus[] = ['queued', 'running', 'waiting']

export const STATUS_TONE: Record<TaskStatus, 'default' | 'info' | 'warning' | 'success' | 'error'> = {
  queued: 'default',
  running: 'info',
  waiting: 'warning',
  done: 'success',
  failed: 'error',
  stopped: 'default',
}

export const APPROVALS: { value: Approval; label: string; hint: string }[] = [
  { value: 'publish', label: '发布前问我', hint: '查看和 ThingPrism 里的修改直接做；发布、重试、取消、改时间先问你' },
  { value: 'write', label: '每个改动都问我', hint: '只有查看直接做；新建、生成平台稿、写建议、检查登录和发布都先问你' },
]

export const REPEATS: { value: Repeat; label: string }[] = [
  { value: 'daily', label: '每天' },
  { value: 'weekdays', label: '工作日' },
  { value: 'weekly', label: '每周' },
]

export const WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

export function repeatLabel(s: Pick<Schedule, 'repeat' | 'weekday' | 'time'>): string {
  const day = s.repeat === 'weekly' ? WEEKDAYS[s.weekday] : REPEATS.find((r) => r.value === s.repeat)?.label
  return `${day} ${s.time}`
}

export const ACCESS: { value: Access; label: string; hint: string }[] = [
  { value: 'read', label: '只读', hint: '查看作品、平台稿、账号、发布和复盘' },
  { value: 'write', label: '可修改', hint: '再加上新建作品、生成平台稿、写建议、保存笔记、检查登录' },
  { value: 'publish', label: '可发布', hint: '再加上发布、重试、取消和改时间：每次都要你在「AI 任务」里确认后才执行' },
]

export function browserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Shanghai'
  } catch {
    return 'Asia/Shanghai'
  }
}

export function useTemplates(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['agent-templates', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/agent/templates', { params: { path: ws(toValue(workspaceId)) } })),
    staleTime: Infinity,
  })
}

export function useTools(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['agent-tools', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/agent/tools', { params: { path: ws(toValue(workspaceId)) } })),
    staleTime: Infinity,
  })
}

export function useTasks(
  workspaceId: MaybeRefOrGetter<string>,
  filter: MaybeRefOrGetter<{ mine: boolean; status?: TaskStatus[]; scheduleId?: string }>,
) {
  return useQuery({
    queryKey: computed(() => ['agent-tasks', toValue(workspaceId), toValue(filter)]),
    queryFn: () => {
      const f = toValue(filter)
      return unwrap(
        api.GET('/api/workspaces/{workspace_id}/agent/tasks', {
          params: {
            path: ws(toValue(workspaceId)),
            query: { mine: f.mine, status: f.status, schedule_id: f.scheduleId, limit: 50 },
          },
        }),
      )
    },
    refetchInterval: (query) => (query.state.data?.items.some((t) => ACTIVE.includes(t.status)) ? 2_000 : 15_000),
  })
}

export function useTask(workspaceId: MaybeRefOrGetter<string>, taskId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['agent-task', toValue(workspaceId), toValue(taskId)]),
    queryFn: () =>
      unwrap(
        api.GET('/api/workspaces/{workspace_id}/agent/tasks/{task_id}', {
          params: { path: { ...ws(toValue(workspaceId)), task_id: toValue(taskId) } },
        }),
      ),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      if (!status) return false
      return status === 'waiting' ? 5_000 : ACTIVE.includes(status) ? 1_000 : false
    },
  })
}

export function createTask(workspaceId: string, body: Schemas['TaskCreate']) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/agent/tasks', { params: { path: ws(workspaceId) }, body }))
}

const taskPath = (workspaceId: string, taskId: string) => ({ path: { ...ws(workspaceId), task_id: taskId } })

export function stopTask(workspaceId: string, taskId: string) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/agent/tasks/{task_id}/stop', { params: taskPath(workspaceId, taskId) }))
}

export function continueTask(workspaceId: string, taskId: string, text: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/agent/tasks/{task_id}/messages', { params: taskPath(workspaceId, taskId), body: { text } }),
  )
}

export function decideStep(workspaceId: string, taskId: string, stepId: string, approve: boolean, note = '') {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/agent/tasks/{task_id}/steps/{step_id}/decision', {
      params: { path: { ...ws(workspaceId), task_id: taskId, step_id: stepId } },
      body: { approve, note },
    }),
  )
}

export function deleteTask(workspaceId: string, taskId: string) {
  return unwrap(api.DELETE('/api/workspaces/{workspace_id}/agent/tasks/{task_id}', { params: taskPath(workspaceId, taskId) }))
}

export function useSchedules(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['agent-schedules', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/agent/schedules', { params: { path: ws(toValue(workspaceId)) } })),
    refetchInterval: 30_000,
  })
}

export function saveSchedule(workspaceId: string, body: ScheduleIn, scheduleId?: string) {
  return scheduleId
    ? unwrap(
        api.PUT('/api/workspaces/{workspace_id}/agent/schedules/{schedule_id}', {
          params: { path: { ...ws(workspaceId), schedule_id: scheduleId } },
          body,
        }),
      )
    : unwrap(api.POST('/api/workspaces/{workspace_id}/agent/schedules', { params: { path: ws(workspaceId) }, body }))
}

export function deleteSchedule(workspaceId: string, scheduleId: string) {
  return unwrap(
    api.DELETE('/api/workspaces/{workspace_id}/agent/schedules/{schedule_id}', {
      params: { path: { ...ws(workspaceId), schedule_id: scheduleId } },
    }),
  )
}

export function runSchedule(workspaceId: string, scheduleId: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/agent/schedules/{schedule_id}/run', {
      params: { path: { ...ws(workspaceId), schedule_id: scheduleId } },
    }),
  )
}

export function useMcpInfo(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['mcp-info', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/mcp/info', { params: { path: ws(toValue(workspaceId)) } })),
    staleTime: Infinity,
  })
}

export function useAccessTokens(workspaceId: MaybeRefOrGetter<string>) {
  return useQuery({
    queryKey: computed(() => ['access-tokens', toValue(workspaceId)]),
    queryFn: () => unwrap(api.GET('/api/workspaces/{workspace_id}/mcp/tokens', { params: { path: ws(toValue(workspaceId)) } })),
  })
}

export function createAccessToken(workspaceId: string, body: Schemas['TokenCreate']) {
  return unwrap(api.POST('/api/workspaces/{workspace_id}/mcp/tokens', { params: { path: ws(workspaceId) }, body }))
}

export function revokeAccessToken(workspaceId: string, tokenId: string) {
  return unwrap(
    api.POST('/api/workspaces/{workspace_id}/mcp/tokens/{token_id}/revoke', {
      params: { path: { ...ws(workspaceId), token_id: tokenId } },
    }),
  )
}
