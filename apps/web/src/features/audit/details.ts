import { ROLE_LABELS, type Role } from '@/app/navigation'
import { METRIC_LABELS, type Metric } from '@/features/insights/metrics'
import type { Schemas } from '@/shared/api/client'
import { formatDateTime } from '@/shared/lib/format'

export type AuditEvent = Schemas['AuditEventOut']

const yesNo = (yes: string, no: string) => (value: unknown) => (value ? yes : no)

const SESSION_KINDS: Record<string, string> = { login: '登录', takeover: '接管', finish: '手动完成', check: '检查登录' }

/** How each detail reads; ids and unknown keys are left out. */
function readers(platformName: (id: string) => string): Record<string, (value: unknown) => string> {
  return {
    result: (v) => String(v),
    platform: (v) => platformName(String(v)),
    account: (v) => `账号「${String(v)}」`,
    role: (v) => `角色：${ROLE_LABELS[v as Role] ?? String(v)}`,
    from: (v) => `原来：${ROLE_LABELS[v as Role] ?? String(v)}`,
    to: (v) => `改为：${ROLE_LABELS[v as Role] ?? String(v)}`,
    email: (v) => String(v),
    attempt: (v) => `第 ${String(v)} 次`,
    reason: (v) => String(v),
    logged_in: yesNo('已登录', '未登录'),
    published: yesNo('平台上已发布', '平台上没有发布'),
    ip: (v) => `出口 ${String(v)}`,
    exit_ip: (v) => `出口 ${String(v)}`,
    location: (v) => String(v),
    scheduled_at: (v) => `计划 ${formatDateTime(String(v))}`,
    kind: (v) => SESSION_KINDS[String(v)] ?? String(v),
    name: (v) => String(v),
    message: (v) => String(v),
    // Page changes and paused platform queues.
    step: (v) => `步骤：${String(v)}`,
    reports: (v) => `${String(v)} 次`,
    waiting: (v) => `${String(v)} 条发布在等`,
    // 平台数据: values typed in, and the size of an import.
    ...Object.fromEntries(
      (Object.keys(METRIC_LABELS) as Metric[]).map((m) => [m, (v: unknown) => `${METRIC_LABELS[m]} ${Number(v).toLocaleString('zh-CN')}`]),
    ),
    rows: (v) => `${String(v)} 行`,
    posts: (v) => `${String(v)} 条帖子`,
    values: (v) => `${String(v)} 个数字`,
  }
}

/** One line saying what an audit event recorded, for people. A check's result already says
 * whether the account was signed in, so ``logged_in`` is not repeated next to it. ``omit`` leaves
 * out what the reader already knows (an account's own timeline need not name the account). */
export function auditDetails(
  event: AuditEvent,
  platformName: (id: string) => string = (id) => id,
  omit: readonly string[] = [],
): string {
  const read = readers(platformName)
  const details = event.details ?? {}
  return Object.entries(details)
    .filter(([key, value]) => key in read && !omit.includes(key) && value !== null && value !== '' && typeof value !== 'object')
    .filter(([key]) => !(key === 'logged_in' && 'result' in details))
    .map(([key, value]) => read[key]!(value))
    .join(' · ')
}
