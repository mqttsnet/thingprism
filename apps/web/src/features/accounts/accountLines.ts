import { parseTable, unguard } from '@/shared/lib/csv'

import type { AccountIn } from './api'

export type Field = 'platform' | 'name' | 'platform_uid' | 'tags' | 'notes' | 'proxy' | 'owner' | 'runner'

/** The columns, in the order used when the pasted rows have no title row. The account export
 * starts with the same columns, so an exported file can be imported again. */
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
  /** 1-based row of the pasted table, counting a title row, as a spreadsheet numbers it. */
  row: number
  account?: AccountIn
  /** How the row reads, for the preview. */
  shown: { platform: string; name: string; uid: string; tags: string[]; proxy: string; owner: string; runner: string }
  /** Why the row is not added; null when it will be. */
  problem: string | null
}

const DIRECT = new Set(['直连', '无', '不用代理', '-', '—'])
const norm = (s: string) => s.toLowerCase().replace(/\s+/g, '')

/** Columns from a title row, or null when the first row is an account. */
function titleRow(cells: string[]): (Field | null)[] | null {
  const fields = cells.map((cell) => COLUMNS.find((c) => c.aliases.some((a) => norm(a) === norm(cell)))?.field ?? null)
  return fields.includes('name') && fields.filter(Boolean).length >= 2 ? fields : null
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
 * account meant to go through a proxy must not log in directly.
 */
export function parseAccounts(text: string, ctx: ImportContext): { titled: boolean; rows: ParsedAccount[] } {
  const table = parseTable(text)
  const titles = table.length ? titleRow(table[0]!) : null
  const fields: (Field | null)[] = titles ?? COLUMNS.map((c) => c.field)
  const names = new Set(ctx.existing.map((a) => `${a.platform}|${a.name.trim().toLowerCase()}`))
  const uids = new Set(ctx.existing.filter((a) => a.platform_uid).map((a) => `${a.platform}|${a.platform_uid}`))
  const seenNames = new Set<string>()
  const seenUids = new Set<string>()

  const rows = table.flatMap((cells, index): ParsedAccount[] => {
    if ((titles && index === 0) || cells[0]?.startsWith('#')) return []
    const cell = (field: Field) => unguard(cells[fields.indexOf(field)] ?? '').trim()
    const shown = {
      platform: cell('platform'),
      name: cell('name'),
      uid: cell('platform_uid'),
      tags: [...new Set(cell('tags').split(/[,，、;；|\s]+/).filter(Boolean))],
      proxy: cell('proxy'),
      owner: cell('owner'),
      runner: cell('runner'),
    }
    const result = (problem: string | null, account?: AccountIn): ParsedAccount[] => [{ row: index + 1, shown, problem, account }]

    if (!shown.platform) return result('没有写平台')
    const platform = ctx.platforms.find((p) => [p.id, p.name, p.short ?? ''].some((v) => v && norm(v) === norm(shown.platform)))
    if (!platform) return result(`不认识的平台「${shown.platform}」`)
    shown.platform = platform.name
    if (!shown.name) return result('没有写名称')
    if (shown.name.length > 80) return result('名称最多 80 个字')
    if (shown.uid.length > 128) return result('平台 ID 最多 128 个字')
    const notes = cell('notes')
    if (notes.length > 500) return result('备注最多 500 个字')
    if (shown.tags.length > 20) return result('标签最多 20 个')

    let proxyId = ctx.proxyId
    if (DIRECT.has(shown.proxy)) proxyId = null
    else if (shown.proxy) {
      const proxy = pick(ctx.proxies, (p) => p.name === shown.proxy || norm(`${p.host}:${p.port}`) === norm(shown.proxy), '代理', shown.proxy)
      if (typeof proxy === 'string') return result(proxy.startsWith('没有') ? `${proxy}，先在「代理」里添加` : `${proxy.split('，')[0]}，请写成 主机:端口`)
      proxyId = proxy.id
    }
    let ownerId: string | null = null
    if (shown.owner) {
      const owner = pick(ctx.members, (m) => m.email.toLowerCase() === shown.owner.toLowerCase() || m.display_name === shown.owner, '成员', shown.owner)
      if (typeof owner === 'string') return result(owner)
      ownerId = owner.user_id
    }
    let runnerId = ctx.runnerId
    if (shown.runner) {
      const runner = pick(ctx.runners, (r) => r.name === shown.runner, '执行节点', shown.runner)
      if (typeof runner === 'string') return result(runner)
      runnerId = runner.id
    }

    const nameKey = `${platform.id}|${shown.name.toLowerCase()}`
    const uidKey = shown.uid ? `${platform.id}|${shown.uid}` : null
    if ((uidKey && seenUids.has(uidKey)) || seenNames.has(nameKey)) return result('和前面的行重复')
    seenNames.add(nameKey)
    if (uidKey) seenUids.add(uidKey)
    if (uidKey && uids.has(uidKey)) return result('已经有平台 ID 相同的账号')
    if (names.has(nameKey)) return result('已经有同名的账号')

    return result(null, {
      platform: platform.id,
      name: shown.name,
      platform_uid: shown.uid || null,
      tags: shown.tags,
      notes,
      proxy_id: proxyId,
      owner_id: ownerId,
      runner_id: runnerId,
    })
  })
  return { titled: !!titles, rows }
}
