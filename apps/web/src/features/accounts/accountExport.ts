import { toCsv } from '@/shared/lib/csv'

import { COLUMNS, PROBLEM_COLUMN, ROW_COLUMN, STATE_COLUMNS } from './accountLines'
import type { Account } from './api'

const pad = (n: number) => String(n).padStart(2, '0')

/** "2026-12-09 14:31" in local time: what a spreadsheet reads as a date. */
export function sheetTime(value: string | Date | null): string {
  if (!value) return ''
  const d = typeof value === 'string' ? new Date(value) : value
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/**
 * The accounts as a CSV file. The first columns are the ones 批量添加 reads (with their titles), so
 * the file can be imported into another workspace; the rest describe each account's state. Login
 * data, cookies and proxy passwords are never part of it.
 */
export function accountsCsv(accounts: Account[], platformName: (id: string) => string): string {
  const head = [...COLUMNS.map((c) => c.label), ...STATE_COLUMNS]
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

const stamp = (now: Date) => `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`

export function exportFileName(now: Date = new Date()): string {
  return `平台账号-${stamp(now)}.csv`
}

export function problemsFileName(what: string, now: Date = new Date()): string {
  return `平台账号-${what}-${stamp(now)}.csv`
}

/**
 * Rows of a pasted table or file that were not added, to fix in a spreadsheet and import again:
 * 行号 (where the row was) and 问题 (why it was not added) first, then the row's cells under the
 * titles it was read with, or the import's column names when it had none. An import reads past
 * 行号 and 问题.
 */
export function problemsCsv(head: string[] | null, rows: { row: number; cells: string[]; problem: string }[]): string {
  const width = Math.max(head?.length ?? COLUMNS.length, ...rows.map((r) => r.cells.length))
  const titles = Array.from({ length: width }, (_, i) => (head ? head[i] : COLUMNS[i]?.label) ?? '')
  const cells = (r: { cells: string[] }) => Array.from({ length: width }, (_, i) => r.cells[i] ?? '')
  return toCsv([[ROW_COLUMN, PROBLEM_COLUMN, ...titles], ...rows.map((r) => [String(r.row), r.problem, ...cells(r)])])
}
