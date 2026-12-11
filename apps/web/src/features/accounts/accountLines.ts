import { parseRows, unguard } from '@/shared/lib/csv'

import type { AccountIn } from './api'

export type Field = 'platform' | 'name' | 'platform_uid' | 'tags' | 'notes' | 'proxy' | 'owner' | 'runner'

/** The columns, in the order used when the pasted rows have no title row. The account export and
 * the import template start with the same columns, so their files can be imported. */
export const COLUMNS: { field: Field; label: string; aliases: string[] }[] = [
  { field: 'platform', label: '平台', aliases: ['平台', 'platform'] },
  { field: 'name', label: '名称', aliases: ['名称', '账号', '账号名称', '账号名', 'name'] },
  { field: 'platform_uid', label: '平台 ID', aliases: ['平台id', '账号id', 'uid', 'platformid', 'platform_uid'] },
  { field: 'tags', label: '标签', aliases: ['标签', 'tags', 'tag'] },
  { field: 'notes', label: '备注', aliases: ['备注', 'notes', 'note'] },
  { field: 'proxy', label: '代理', aliases: ['代理', 'proxy'] },
  { field: 'owner', label: '负责人', aliases: ['负责人', 'owner'] },
  { field: 'runner', label: '执行节点', aliases: ['执行节点', '节点', 'runner'] },
]

/** What the server accepts (schemas.AccountIn), checked here so the row and cell can be shown. */
export const LIMITS = { name: 80, platform_uid: 128, notes: 500, tags: 20, tag: 20 } as const

/** Columns the account export adds after COLUMNS to describe each account's state. */
export const STATE_COLUMNS = ['状态', '状态说明', '已暂停', '出口 IP', '出口位置', '最近登录', '最近检查', '添加时间']

/** Columns a file of rows that were not added starts with (accountExport.problemsCsv). */
export const ROW_COLUMN = '行号'
export const PROBLEM_COLUMN = '问题'

/** What the rows are matched against. */
export interface ImportContext {
  platforms: { id: string; name: string; short?: string }[]
  proxies: { id: string; name: string; host: string; port: number }[]
  members: { user_id: string; display_name: string; email: string }[]
  runners: { id: string; name: string }[]
  existing: { platform: string; name: string; platform_uid: string | null }[]
  /** For rows that leave 代理 empty: a proxy, or null to connect directly. */
  proxyId: string | null
  /** For rows that leave 执行节点 empty. */
  runnerId: string | null
}

export interface ParsedAccount {
  /** 1-based row of the pasted table, counting a title row and empty rows, as a spreadsheet numbers it. */
  row: number
  /** The row's cells as read, to write the row out again. */
  cells: string[]
  account?: AccountIn
  /** How the row reads, for the preview. */
  shown: { platform: string; name: string; uid: string; tags: string[]; notes: string; proxy: string; owner: string; runner: string }
  /** Why the row is not added; null when it will be. */
  problem: string | null
  /** The cell the problem is in. */
  field: Field | null
}

/** A column whose cells are not read: its title is not one of COLUMNS, or the column is repeated. */
export interface UnknownColumn {
  /** 1-based, as a spreadsheet counts columns. */
  column: number
  /** The title as written; empty when the column has none. */
  title: string
  /** What the title probably meant, or why it is not read. */
  hint: string | null
}

export interface ParsedTable {
  /** Whether the first row was read as titles. */
  titled: boolean
  /** The title row as read, or null. */
  head: string[] | null
  rows: ParsedAccount[]
  /** Rows starting with #: instructions and examples (as in the template) or notes. */
  comments: number
  /** Columns that are not imported although they have a title or content. The export's state
   * columns and 行号 / 问题 are skipped knowingly and not listed. */
  unknown: UnknownColumn[]
}

const DIRECT = new Set(['直连', '无', '不用代理', '-', '—'])
const norm = (s: string) => s.toLowerCase().replace(/\s+/g, '')
const SKIPPED = new Set([...STATE_COLUMNS, ROW_COLUMN, PROBLEM_COLUMN].map(norm))
/** How Excel shows a long number in a cell formatted as 常规: the digits after the sixth are gone. */
const SCIENTIFIC = /^\d+(\.\d+)?e\+\d+$/i
/** Titles of login data, which is never imported. */
const LOGIN_DATA = /cookie|密码|password|token|令牌|验证码|session/i

const column = (title: string) => COLUMNS.find((c) => c.aliases.some((a) => norm(a) === norm(title)))

/** Columns from a title row, or null when the first row is an account. */
function titleRow(cells: string[]): (Field | null)[] | null {
  const fields = cells.map((cell) => column(cell)?.field ?? null)
  return fields.includes('name') && fields.filter(Boolean).length >= 2 ? fields : null
}

/** The one column a title not read seems to mean (「代理地址」 → 代理), unless that column is read already. */
function guess(title: string, read: (Field | null)[]): string | null {
  const t = norm(title)
  if (LOGIN_DATA.test(t)) return '登录信息不会导入：账号添加后在列表里逐个登录'
  const found = COLUMNS.filter((c) => c.aliases.some((a) => norm(a).length >= 2 && t.includes(norm(a))))
  const only = found.length === 1 ? found[0]! : null
  return only && !read.includes(only.field) ? `是不是「${only.label}」？标题要写成「${only.label}」才会读取` : null
}

/** The one item `name` refers to, or a reason it does not refer to exactly one. */
function pick<T>(items: T[], matches: (item: T) => boolean, what: string, name: string): T | string {
  const found = items.filter(matches)
  if (found.length === 1) return found[0]!
  return found.length ? `有 ${found.length} 个${what}叫「${name}」，请写得更具体` : `没有叫「${name}」的${what}`
}

/**
 * Accounts from rows pasted from a spreadsheet or read from a CSV file. Only 平台 and 名称 are
 * required. A row repeating an earlier one, or naming an account already there (same platform and
 * name, or same platform ID), is shown but not added, as the server would skip it anyway. A proxy,
 * member or runner that cannot be found stops the row rather than being left out silently: an
 * account meant to go through a proxy must not log in directly. For the same reason a column that
 * is not read (a title like 「代理地址」) is reported, for the person to confirm before importing.
 */
export function parseAccounts(text: string, ctx: ImportContext): ParsedTable {
  const table = parseRows(text)
  const isComment = (r: { cells: string[] }) => !!r.cells[0]?.startsWith('#')
  const first = table.find((r) => !isComment(r))
  const titles = first ? titleRow(first.cells) : null
  const head = titles ? first!.cells : null
  // A column repeated under another title (代理 and proxy) is read once, from the first.
  const fields: (Field | null)[] = titles ? titles.map((f, i) => (f && titles.indexOf(f) < i ? null : f)) : COLUMNS.map((c) => c.field)
  const names = new Set(ctx.existing.map((a) => `${a.platform}|${a.name.trim().toLowerCase()}`))
  const uids = new Set(ctx.existing.filter((a) => a.platform_uid).map((a) => `${a.platform}|${a.platform_uid}`))
  const seenNames = new Set<string>()
  const seenUids = new Set<string>()
  const body = table.filter((r) => !isComment(r) && !(titles && r === first))
  const comments = table.filter(isComment).length

  const rows = body.map(({ row, cells }): ParsedAccount => {
    const cell = (field: Field) => unguard(cells[fields.indexOf(field)] ?? '').trim()
    const shown = {
      platform: cell('platform'),
      name: cell('name'),
      uid: cell('platform_uid'),
      tags: [...new Set(cell('tags').split(/[,，、;；|\s]+/).filter(Boolean))],
      notes: cell('notes'),
      proxy: cell('proxy'),
      owner: cell('owner'),
      runner: cell('runner'),
    }
    const result = (problem: string | null, field: Field | null, account?: AccountIn): ParsedAccount => ({ row, cells, shown, problem, field, account })
    const tooLong = (what: string, max: number, length: number) => `${what}最多 ${max} 个字，这里有 ${length} 个`

    if (!shown.platform) return result('没有写平台', 'platform')
    const platform = ctx.platforms.find((p) => [p.id, p.name, p.short ?? ''].some((v) => v && norm(v) === norm(shown.platform)))
    if (!platform) return result(`不认识的平台「${shown.platform}」`, 'platform')
    shown.platform = platform.name
    if (!shown.name) return result('没有写名称', 'name')
    if (shown.name.length > LIMITS.name) return result(tooLong('名称', LIMITS.name, shown.name.length), 'name')
    if (SCIENTIFIC.test(shown.uid)) return result('平台 ID 被表格改成了科学计数法，原来的数字已经丢了：把这一列设成「文本」后重新填写', 'platform_uid')
    if (shown.uid.length > LIMITS.platform_uid) return result(tooLong('平台 ID ', LIMITS.platform_uid, shown.uid.length), 'platform_uid')
    if (shown.tags.length > LIMITS.tags) return result(`标签最多 ${LIMITS.tags} 个，这里有 ${shown.tags.length} 个`, 'tags')
    const long = shown.tags.find((t) => t.length > LIMITS.tag)
    if (long) return result(`标签「${long}」太长：每个标签最多 ${LIMITS.tag} 个字`, 'tags')
    if (shown.notes.length > LIMITS.notes) return result(tooLong('备注', LIMITS.notes, shown.notes.length), 'notes')

    let proxyId = ctx.proxyId
    if (DIRECT.has(shown.proxy)) proxyId = null
    else if (shown.proxy) {
      const proxy = pick(ctx.proxies, (p) => p.name === shown.proxy || norm(`${p.host}:${p.port}`) === norm(shown.proxy), '代理', shown.proxy)
      if (typeof proxy === 'string') return result(proxy.startsWith('没有') ? `${proxy}，先在「代理」里添加` : `${proxy.split('，')[0]}，请写成 主机:端口`, 'proxy')
      proxyId = proxy.id
    }
    let ownerId: string | null = null
    if (shown.owner) {
      const owner = pick(ctx.members, (m) => m.email.toLowerCase() === shown.owner.toLowerCase() || m.display_name === shown.owner, '成员', shown.owner)
      if (typeof owner === 'string') return result(owner, 'owner')
      ownerId = owner.user_id
    }
    let runnerId = ctx.runnerId
    if (shown.runner) {
      const runner = pick(ctx.runners, (r) => r.name === shown.runner, '执行节点', shown.runner)
      if (typeof runner === 'string') return result(runner, 'runner')
      runnerId = runner.id
    }

    const nameKey = `${platform.id}|${shown.name.toLowerCase()}`
    const uidKey = shown.uid ? `${platform.id}|${shown.uid}` : null
    if (uidKey && seenUids.has(uidKey)) return result('和前面的行重复', 'platform_uid')
    if (seenNames.has(nameKey)) return result('和前面的行重复', 'name')
    seenNames.add(nameKey)
    if (uidKey) seenUids.add(uidKey)
    if (uidKey && uids.has(uidKey)) return result('已经有平台 ID 相同的账号', 'platform_uid')
    if (names.has(nameKey)) return result('已经有同名的账号', 'name')

    return result(null, null, {
      platform: platform.id,
      name: shown.name,
      platform_uid: shown.uid || null,
      tags: shown.tags,
      notes: shown.notes,
      proxy_id: proxyId,
      owner_id: ownerId,
      runner_id: runnerId,
    })
  })

  // Every column with a title or any content that is not read, except the ones skipped knowingly.
  const width = Math.max(head?.length ?? 0, ...body.map((r) => r.cells.length))
  const unknown: UnknownColumn[] = []
  for (let i = 0; i < width; i++) {
    if (fields[i]) continue
    const title = head?.[i] ?? ''
    if (SKIPPED.has(norm(title))) continue
    if (!title && !body.some((r) => r.cells[i])) continue
    const repeated = titles?.[i] ? titles.indexOf(titles[i]!) : -1
    const hint =
      repeated >= 0
        ? `和第 ${repeated + 1} 列「${head![repeated]}」重复，只读取前面那一列`
        : title
          ? guess(title, fields)
          : titles
            ? '这一列没有标题'
            : `没有标题行时只读取前 ${COLUMNS.length} 列`
    unknown.push({ column: i + 1, title, hint })
  }
  return { titled: !!titles, head, rows, comments, unknown }
}
