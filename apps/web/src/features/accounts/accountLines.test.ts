import { describe, expect, it } from 'vitest'

import { accountsCsv } from './accountExport'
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

  it('read the columns by title, in any order, ignoring the ones they do not know', () => {
    const { titled, rows } = parseAccounts('名称,状态,平台,代理\n家居号,正常,KUAISHOU,10.0.0.1:8080\n小号,,抖,直连', { ...ctx, proxyId: 'p1' })
    expect(titled).toBe(true)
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
