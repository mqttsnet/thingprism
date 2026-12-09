import { toCsv } from '@/shared/lib/csv'

import { COLUMNS } from './accountLines'
import type { Account } from './api'

const pad = (n: number) => String(n).padStart(2, '0')

/** "2026-12-09 14:31" in local time: what a spreadsheet reads as a date. */
export function sheetTime(value: string | Date | null): string {
  if (!value) return ''
  const d = typeof value === 'string' ? new Date(value) : value
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

const EXTRA = ['状态', '状态说明', '已暂停', '出口 IP', '出口位置', '最近登录', '最近检查', '添加时间']

/**
 * The accounts as a CSV file. The first columns are the ones 批量添加 reads (with their titles), so
 * the file can be imported into another workspace; the rest describe each account's state. Login
 * data, cookies and proxy passwords are never part of it.
 */
export function accountsCsv(accounts: Account[], platformName: (id: string) => string): string {
  const head = [...COLUMNS.map((c) => c.label), ...EXTRA]
  const rows = accounts.map((a) => [
    platformName(a.platform),
    a.name,
    a.platform_uid ?? '',
    a.tags.join('、'),
    a.notes,
    a.environment.proxy_name ?? '直连',
    a.owner_name ?? '',
    a.environment.runner_name ?? '',
    a.status_label,
    (a.paused ? a.paused_reason : a.status_reason) ?? '',
    a.paused ? '是' : '',
    a.environment.exit_ip ?? '',
    a.environment.exit_location ?? '',
    sheetTime(a.last_login_at),
    sheetTime(a.last_checked_at),
    sheetTime(a.created_at),
  ])
  return toCsv([head, ...rows])
}

export function exportFileName(now: Date = new Date()): string {
  return `平台账号-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}.csv`
}
