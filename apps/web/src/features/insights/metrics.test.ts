import { describe, expect, it } from 'vitest'

import { parseCount, parseMetricRows, parseWhen } from './metricLines'
import { ago, formatCount, shortDateTime, sourceLabel } from './metrics'

const PLATFORMS = [
  { id: 'xiaohongshu', name: '小红书', short: '红' },
  { id: 'douyin', name: '抖音', short: '抖' },
]
const NOW = new Date(2026, 11, 10, 15, 0, 0)

describe('source labels', () => {
  it('says where values came from and when', () => {
    const twoHours = new Date(NOW.getTime() - 2 * 3600_000).toISOString()
    expect(sourceLabel(['official'], twoHours, NOW)).toBe('官方接口 · 2 小时前')
    expect(sourceLabel(['import'], new Date(2026, 11, 8, 9).toISOString(), NOW)).toBe('导入 · 12-08')
    expect(sourceLabel(['manual', 'import'], new Date(2026, 11, 8, 9).toISOString(), NOW)).toBe('导入、手填 · 12-08')
    expect(sourceLabel(['official'], new Date(2025, 0, 2).toISOString(), NOW)).toBe('官方接口 · 2025-01-02')
    expect(sourceLabel([], null, NOW)).toBe('未接入')
  })

  it('shows counts as platforms do', () => {
    expect(formatCount(1234)).toBe('1,234')
    expect(formatCount(123_456)).toBe('12.3 万')
    expect(formatCount(1_000_000)).toBe('100 万')
    expect(formatCount(250_000_000)).toBe('2.5 亿')
    expect(ago(new Date(NOW.getTime() - 30_000), NOW)).toBe('刚刚')
    expect(ago(new Date(NOW.getTime() - 3 * 86400_000), NOW)).toBe('3 天前')
    expect(shortDateTime(new Date(2026, 11, 9, 7, 5), NOW)).toBe('12-09 07:05')
  })
})

describe('metric table import', () => {
  it('reads exact counts and refuses rounded ones', () => {
    expect(parseCount('1,234')).toBe(1234)
    expect(parseCount('')).toBeNull()
    expect(parseCount('-')).toBeNull()
    expect(parseCount('1.2万')).toBe('rounded')
    expect(parseCount('12k')).toBe('rounded')
    expect(parseCount('很多')).toBe('bad')
  })

  it('reads dates in the browser time zone; a bare date is the end of that day', () => {
    expect(parseWhen('2026-12-08 10:30', NOW)).toEqual(new Date(2026, 11, 8, 10, 30))
    expect(parseWhen('2026年12月8日', NOW)).toEqual(new Date(2026, 11, 8, 23, 59, 59))
    expect(parseWhen('2026/12/10', NOW)).toEqual(NOW) // today: now, not tonight
    expect(parseWhen('2026-02-30', NOW)).toBe('bad')
    expect(parseWhen('昨天', NOW)).toBe('bad')
  })

  it('maps titled columns and explains rows it will not send', () => {
    const text = [
      '笔记链接\t平台\t笔记标题\t阅读量\t点赞数\t评论\t收藏\t分享/转发\t统计时间',
      'https://www.xiaohongshu.com/explore/64f0\t小红书\t陶杯\t1,200\t35\t\t4\t-\t2026-12-08',
      '\t红\t陶杯\t\t\t\t\t\t',
      '\t微博\t陶杯\t3\t\t\t\t\t',
      '\t\t\t3\t\t\t\t\t',
      'https://x\t\t\t1.2万\t\t\t\t\t',
      'https://x\t\t\t3\t\t\t\t\t明天',
    ].join('\n')
    const { titled, rows } = parseMetricRows(text, { platforms: PLATFORMS, now: NOW })
    expect(titled).toBe(true)
    expect(rows[0]!.problem).toBeNull()
    expect(rows[0]!.row).toEqual({
      line: 2,
      link: 'https://www.xiaohongshu.com/explore/64f0',
      post_id: null,
      platform: 'xiaohongshu',
      account: null,
      title: '陶杯',
      observed_at: new Date(2026, 11, 8, 23, 59, 59).toISOString(),
      values: { views: 1200, likes: 35, saves: 4 },
    })
    expect(rows.slice(1).map((r) => [r.line, r.problem])).toEqual([
      [3, '这一行没有数据'],
      [4, '不认识的平台「微博」'],
      [5, '没有链接、帖子 ID 或标题，找不到对应的发布'],
      [6, '「1.2万」是平台取整后的约数，请填准确的数字'],
      [7, '数据时间「明天」看不懂，请写成 2026-12-08 或 2026-12-08 10:30'],
    ])
  })

  it('needs a title row that names at least one metric', () => {
    expect(parseMetricRows('https://x\t12\t3', { platforms: PLATFORMS, now: NOW })).toEqual({ titled: false, rows: [] })
  })
})
