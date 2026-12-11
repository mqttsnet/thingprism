import { describe, expect, it } from 'vitest'

import { accountsCsv, problemsCsv } from './accountExport'
import { parseAccounts, type ImportContext } from './accountLines'
import { account } from './testAccount'

const ctx: ImportContext = {
  platforms: [
    { id: 'douyin', name: '抖音', short: '抖' },
    { id: 'kuaishou', name: '快手', short: '快' },
  ],
  proxies: [
    { id: 'p1', name: '上海 1', host: '10.0.0.1', port: 8080 },
    { id: 'p2', name: '同名', host: '10.0.0.2', port: 8080 },
    { id: 'p3', name: '同名', host: '10.0.0.3', port: 8080 },
  ],
  members: [{ user_id: 'u1', display_name: '小王', email: 'wang@example.test' }],
  runners: [
    { id: 'r1', name: '本机' },
    { id: 'r2', name: '机房 A' },
  ],
  existing: [{ platform: 'douyin', name: '已有的号', platform_uid: 'dy_9' }],
  proxyId: null,
  runnerId: 'r1',
}

const problems = (text: string, c: ImportContext = ctx) => parseAccounts(text, c).rows.map((r) => r.problem)

describe('pasted accounts', () => {
  it('read the columns in order when there is no title row', () => {
    const { titled, rows } = parseAccounts('抖音\t美食号\tdy_1\t美食、重点\t工作日更新\t上海 1\t小王\t机房 A', ctx)
    expect(titled).toBe(false)
    expect(rows[0]!.account).toEqual({
      platform: 'douyin',
      name: '美食号',
      platform_uid: 'dy_1',
      tags: ['美食', '重点'],
      notes: '工作日更新',
      proxy_id: 'p1',
      owner_id: 'u1',
      runner_id: 'r2',
    })
  })

  it("read the columns by title, in any order, past the export's state columns", () => {
    const { titled, rows, unknown } = parseAccounts('名称,状态,平台,代理\n家居号,正常,KUAISHOU,10.0.0.1:8080\n小号,,抖,直连', { ...ctx, proxyId: 'p1' })
    expect(titled).toBe(true)
    expect(unknown).toEqual([])
    expect(rows.map((r) => [r.row, r.account?.platform, r.account?.name, r.account?.proxy_id])).toEqual([
      [2, 'kuaishou', '家居号', 'p1'],
      [3, 'douyin', '小号', null],
    ])
  })

  it('use the dialog choices for empty proxy and runner cells', () => {
    const [row] = parseAccounts('抖音,新号', { ...ctx, proxyId: 'p1', runnerId: null }).rows
    expect(row!.account).toMatchObject({ proxy_id: 'p1', runner_id: null })
  })

  it('say why a row is not added', () => {
    expect(
      problems(
        [
          '微博,号',
          ',没有平台',
          '抖音,',
          '抖音,新号,,,,不存在的代理',
          '抖音,新号,,,,同名',
          '抖音,新号,,,,,不认识的人',
          '抖音,新号,,,,,,外地节点',
          '抖音,已有的号',
          '抖音,改名了,dy_9',
          '抖音,好号',
          '抖音,好号',
          '# 这一行是说明',
        ].join('\n'),
      ),
    ).toEqual([
      '不认识的平台「微博」',
      '没有写平台',
      '没有写名称',
      '没有叫「不存在的代理」的代理，先在「代理」里添加',
      '有 2 个代理叫「同名」，请写成 主机:端口',
      '没有叫「不认识的人」的成员',
      '没有叫「外地节点」的执行节点',
      '已经有同名的账号',
      '已经有平台 ID 相同的账号',
      null,
      '和前面的行重复',
    ])
  })

  it('say which cell is wrong', () => {
    const fields = (text: string) => parseAccounts(text, ctx).rows.map((r) => r.field)
    expect(
      fields(
        [
          '微博,号',
          '抖音,',
          '抖音,新号,,,,不存在的代理',
          '抖音,新号,,,,,不认识的人',
          '抖音,新号,,,,,,外地节点',
          '抖音,已有的号',
          '抖音,改名了,dy_9',
          '抖音,好号,dy_1',
          '抖音,另一个号,dy_1',
          '抖音,好号',
        ].join('\n'),
      ),
    ).toEqual(['platform', 'name', 'proxy', 'owner', 'runner', 'name', 'platform_uid', null, 'platform_uid', 'name'])
  })

  it('number rows as the spreadsheet does, counting the title, empty rows and # rows', () => {
    const parsed = parseAccounts('平台,名称\n# 说明\n抖音,一号\n\n,,\n快手,二号\n', ctx)
    expect(parsed.rows.map((r) => [r.row, r.account?.name])).toEqual([
      [3, '一号'],
      [6, '二号'],
    ])
    expect(parsed.comments).toBe(1)
  })

  it('stop an ID a spreadsheet turned into scientific notation, and values that are too long', () => {
    const rows = parseAccounts(
      ['抖音,科学计数法,1.23457E+15', '抖音,整数的科学计数法,1E+15', '抖音,像但不是,1e5abc', `抖音,${'长'.repeat(81)}`, `抖音,长 ID,${'x'.repeat(129)}`, '抖音,长标签,,标签一、这个标签有二十一个字这个标签有二十一个字啊', `抖音,长备注,,,${'备'.repeat(501)}`].join('\n'),
      ctx,
    ).rows
    expect(rows.map((r) => r.field)).toEqual(['platform_uid', 'platform_uid', null, 'name', 'platform_uid', 'tags', 'notes'])
    expect(rows[0]!.problem).toContain('科学计数法')
    expect(rows[3]!.problem).toBe('名称最多 80 个字，这里有 81 个')
    expect(rows[5]!.problem).toContain('每个标签最多 20 个字')
    expect(rows[6]!.problem).toBe('备注最多 500 个字，这里有 501 个')
  })

  it('report columns that are not read instead of leaving them out silently', () => {
    const parsed = parseAccounts(
      ['平台,名称,代理地址,备注,Cookie,,标签', '抖音,一号,上海 1,,abc,多出来的,美食', '抖音,二号,,,,,'].join('\n'),
      { ...ctx, proxyId: 'p1' },
    )
    expect(parsed.unknown).toEqual([
      { column: 3, title: '代理地址', hint: '是不是「代理」？标题要写成「代理」才会读取' },
      { column: 5, title: 'Cookie', hint: '登录信息不会导入：账号添加后在列表里逐个登录' },
      { column: 6, title: '', hint: '这一列没有标题' },
    ])
    // No guess when the column it looks like is read already.
    expect(parseAccounts('平台,名称,代理,代理地址\n抖音,一号,直连,上海 1', ctx).unknown).toEqual([{ column: 4, title: '代理地址', hint: null }])
    // 代理地址 is not read, so the row falls back to the default proxy: the dialog asks first.
    expect(parsed.rows[0]!.account).toMatchObject({ proxy_id: 'p1', tags: ['美食'] })

    const repeated = parseAccounts('平台,名称,代理,proxy\n抖音,一号,直连,上海 1', ctx)
    expect(repeated.unknown).toEqual([{ column: 4, title: 'proxy', hint: '和第 3 列「代理」重复，只读取前面那一列' }])
    expect(repeated.rows[0]!.account?.proxy_id).toBeNull()

    const wide = parseAccounts('抖音\t一号\t\t\t\t\t\t\t第九列', ctx)
    expect(wide.unknown).toEqual([{ column: 9, title: '', hint: '没有标题行时只读取前 8 列' }])

    expect(parseAccounts('平台,名称,代理\n抖音,一号,直连', ctx).unknown).toEqual([])
  })

  it('give the problem rows back as a file that imports again, past 行号 and 问题', () => {
    const parsed = parseAccounts(['平台,名称,代理,状态', '抖音,好号,直连,', '抖音,坏号,不存在的代理,', '微博,号,,'].join('\n'), ctx)
    const bad = parsed.rows.filter((r) => r.problem).map((r) => ({ row: r.row, cells: r.cells, problem: r.problem! }))
    const file = problemsCsv(parsed.head, bad)
    expect(file.split('\r\n')[0]).toBe('\uFEFF行号,问题,平台,名称,代理,状态')
    expect(file).toContain('3,没有叫「不存在的代理」的代理，先在「代理」里添加,抖音,坏号,不存在的代理,')

    const fixed = file.replace('不存在的代理,', '上海 1,')
    const again = parseAccounts(fixed, ctx)
    expect(again.titled).toBe(true)
    expect(again.unknown).toEqual([])
    expect(again.rows.map((r) => [r.row, r.account?.name, r.account?.proxy_id, r.problem])).toEqual([
      [2, '坏号', 'p1', null],
      [3, undefined, undefined, '不认识的平台「微博」'],
    ])

    // Pasted without a title row, the file gets the import's column names.
    const untitled = parseAccounts('微博,号', ctx)
    expect(problemsCsv(untitled.head, [{ row: 1, cells: untitled.rows[0]!.cells, problem: 'x' }]).split('\r\n')[0]).toBe(
      '\uFEFF行号,问题,平台,名称,平台 ID,标签,备注,代理,负责人,执行节点',
    )
  })

  it('can be read back from an export', () => {
    const exported = accountsCsv(
      [account({ name: '导出的号', platform_uid: 'dy_2', tags: ['美食', '重点'] }, { proxy_name: '上海 1', runner_name: '机房 A' })],
      (id) => ctx.platforms.find((p) => p.id === id)!.name,
    )
    const [row] = parseAccounts(exported, ctx).rows
    expect(row!.problem).toBeNull()
    expect(row!.account).toMatchObject({ platform: 'douyin', name: '导出的号', platform_uid: 'dy_2', tags: ['美食', '重点'], proxy_id: 'p1', runner_id: 'r2' })
  })
})
