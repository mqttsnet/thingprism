import { describe, expect, it } from 'vitest'

import { BOM, parseTable } from '@/shared/lib/csv'

import { COLUMNS, parseAccounts, type ImportContext } from './accountLines'
import { accountTemplate, COLUMN_HELP } from './accountTemplate'

const platforms = [
  { id: 'douyin', name: '抖音', short: '抖' },
  { id: 'kuaishou', name: '快手', short: '快' },
  { id: 'xiaohongshu', name: '小红书', short: '红' },
]
const ctx: ImportContext = {
  platforms,
  proxies: [{ id: 'p1', name: '上海 1', host: '10.0.0.1', port: 8080 }],
  members: [{ user_id: 'u1', display_name: '小王', email: 'wang@example.test' }],
  runners: [{ id: 'r1', name: '本机' }],
  existing: [],
  proxyId: null,
  runnerId: 'r1',
}

describe('the import template', () => {
  const text = accountTemplate(platforms)
  const rows = parseTable(text)

  it('is a CSV file Excel opens as UTF-8, with the columns the import reads as its title row', () => {
    expect(text.startsWith(BOM)).toBe(true)
    expect(rows[0]).toEqual(COLUMNS.map((c) => c.label))
  })

  it('has only instructions and examples below the title, every one starting with #', () => {
    expect(rows.length).toBeGreaterThan(3)
    for (const row of rows.slice(1)) expect(row[0]).toMatch(/^#/)
  })

  it("lists this workspace's platforms, the required columns, 直连 and the text format for 平台 ID", () => {
    const notes = rows.slice(1).map((r) => r[0]).join('\n')
    expect(notes).toContain('抖音、快手、小红书')
    expect(notes).toContain('「平台」和「名称」必须填写')
    expect(notes).toContain('直连')
    expect(notes).toContain('「文本」')
    expect(notes).toContain('不会读取')
  })

  it('has two examples with obvious placeholders only', () => {
    const examples = rows.filter((r) => r.length > 1 && r[0]!.startsWith('#'))
    expect(examples).toHaveLength(2)
    const cells = examples.flatMap((r) => r.slice(1)).filter(Boolean)
    for (const cell of cells) expect(cell).toMatch(/^(示例|example_\d+$|重点$|直连$)/)
  })

  it('has no column or example for passwords, cookies or tokens', () => {
    const login = /cookie|密码|password|token|令牌|session|验证码/i
    expect(rows[0]!.filter((title) => login.test(title))).toEqual([])
    for (const row of rows.filter((r) => r.length > 1)) for (const cell of row) expect(cell).not.toMatch(login)
    expect(Object.values(COLUMN_HELP).filter((c) => login.test(c.help))).toEqual([])
  })

  it('adds nothing when imported untouched, and reports the skipped rows', () => {
    const parsed = parseAccounts(text, ctx)
    expect(parsed.titled).toBe(true)
    expect(parsed.rows).toEqual([])
    expect(parsed.unknown).toEqual([])
    expect(parsed.comments).toBe(rows.length - 1)
  })

  it('reads a row filled in below the examples, numbered as the spreadsheet numbers it', () => {
    const filled = `${text}抖音,我的美食号,1234567890,美食,,上海 1,小王,本机\r\n`
    const parsed = parseAccounts(filled, ctx)
    expect(parsed.rows.map((r) => [r.row, r.problem, r.account?.name, r.account?.proxy_id])).toEqual([[rows.length + 1, null, '我的美食号', 'p1']])
  })

  it('still works before the platforms are known', () => {
    expect(parseTable(accountTemplate([]))[3]![0]).toContain('还没有可用的平台')
  })
})
