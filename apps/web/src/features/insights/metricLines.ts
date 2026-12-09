import { parseTable, unguard } from '@/shared/lib/csv'

import type { Metric, MetricImportRow, MetricValues } from './metrics'

type Field = 'link' | 'post_id' | 'platform' | 'account' | 'title' | 'observed_at' | Metric

/** Columns of a table exported from a platform's creator center (or typed by hand). The first row
 * names them; titles are matched loosely, since every platform words them differently. */
export const COLUMNS: { field: Field; label: string; aliases: string[] }[] = [
  { field: 'link', label: '链接', aliases: ['链接', '作品链接', '笔记链接', '帖子链接', '视频链接', '文章链接', '地址', 'url', 'link'] },
  { field: 'post_id', label: '帖子 ID', aliases: ['帖子id', '作品id', '笔记id', '视频id', '文章id', 'id', 'postid', 'post_id'] },
  { field: 'platform', label: '平台', aliases: ['平台', 'platform'] },
  { field: 'account', label: '账号', aliases: ['账号', '账号名称', '账号名', 'account'] },
  { field: 'title', label: '标题', aliases: ['标题', '作品标题', '笔记标题', '视频标题', '作品名称', '作品', 'title'] },
  { field: 'views', label: '阅读/播放', aliases: ['阅读/播放', '阅读', '阅读量', '阅读数', '播放', '播放量', '播放数', '浏览', '浏览量', '观看', '观看量', '观看次数', 'views'] },
  { field: 'likes', label: '点赞', aliases: ['点赞', '点赞数', '点赞量', '喜欢', 'likes'] },
  { field: 'comments', label: '评论', aliases: ['评论', '评论数', '评论量', 'comments'] },
  { field: 'shares', label: '分享', aliases: ['分享', '分享数', '分享量', '转发', '转发数', '分享/转发', 'shares'] },
  { field: 'saves', label: '收藏', aliases: ['收藏', '收藏数', '收藏量', 'saves'] },
  { field: 'observed_at', label: '数据时间', aliases: ['数据时间', '统计时间', '导出时间', '日期', '时间', 'observed_at', 'date'] },
]

const VALUE_FIELDS: Metric[] = ['views', 'likes', 'comments', 'shares', 'saves']
export const LIMIT = 500

export interface ImportContext {
  platforms: { id: string; name: string; short?: string }[]
  now?: Date
}

export interface ParsedMetricRow {
  /** 1-based row of the pasted table, counting the title row, as a spreadsheet numbers it. */
  line: number
  row?: MetricImportRow
  /** How the row reads, for the preview. */
  shown: { what: string; platform: string; values: Partial<Record<Metric, number>>; observed: string }
  /** Why the row is not sent; null when it is. */
  problem: string | null
}

const norm = (s: string) => s.toLowerCase().replace(/[\s_（）()]/g, '')

function titleRow(cells: string[]): (Field | null)[] | null {
  const fields = cells.map((cell) => COLUMNS.find((c) => c.aliases.some((a) => norm(a) === norm(cell)))?.field ?? null)
  const values = fields.filter((f) => f && VALUE_FIELDS.includes(f as Metric)).length
  return values ? fields : null
}

/** A count as the platform exported it: "1234", "1,234". "1.2万" is rounded by the platform:
 * it is refused rather than stored as if it were exact. Empty and "-" mean no value. */
export function parseCount(cell: string): number | null | 'bad' | 'rounded' {
  const text = cell.replace(/[,，\s]/g, '')
  if (!text || text === '-' || text === '—' || text === '--') return null
  if (/^\d+$/.test(text)) return Number(text)
  if (/^\d+(\.\d+)?[万wWkK亿]\+?$/.test(text)) return 'rounded'
  return 'bad'
}

/** "2026-12-08", "2026/12/08 10:30", "2026年12月8日 10:30:05" in the browser's time zone. A date
 * without a time means the end of that day (or now, for today). */
export function parseWhen(cell: string, now: Date = new Date()): Date | null | 'bad' {
  const text = cell.trim()
  if (!text) return null
  const m = /^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?:[ T]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$/.exec(text)
  if (!m) return 'bad'
  const [, y, mo, d, h, mi, s] = m
  const date = h
    ? new Date(Number(y), Number(mo) - 1, Number(d), Number(h), Number(mi), Number(s ?? 0))
    : new Date(Number(y), Number(mo) - 1, Number(d), 23, 59, 59)
  if (Number.isNaN(date.getTime()) || date.getMonth() !== Number(mo) - 1) return 'bad'
  if (!h && date > now) return now
  return date
}

/**
 * Rows to import from a table pasted from a spreadsheet or read from a CSV file. The first row
 * must name the columns; a row needs a link, a post ID or a title to find its post, and at least
 * one value. Matching to publish jobs happens on the server.
 */
export function parseMetricRows(text: string, ctx: ImportContext): { titled: boolean; rows: ParsedMetricRow[] } {
  const now = ctx.now ?? new Date()
  const table = parseTable(text)
  const fields = table.length ? titleRow(table[0]!) : null
  if (!fields) return { titled: false, rows: [] }

  const rows = table.slice(1).flatMap((cells, index): ParsedMetricRow[] => {
    if (cells[0]?.startsWith('#')) return []
    const cell = (field: Field) => {
      const at = fields.indexOf(field)
      return at < 0 ? '' : unguard(cells[at] ?? '').trim()
    }
    const link = cell('link')
    const postId = cell('post_id')
    const title = cell('title')
    const shown = { what: link || postId || title, platform: cell('platform'), values: {} as Partial<Record<Metric, number>>, observed: cell('observed_at') }
    const result = (problem: string | null, row?: MetricImportRow): ParsedMetricRow[] => [{ line: index + 2, shown, problem, row }]

    let platform: string | null = null
    if (shown.platform) {
      const found = ctx.platforms.find((p) => [p.id, p.name, p.short ?? ''].some((v) => v && norm(v) === norm(shown.platform)))
      if (!found) return result(`不认识的平台「${shown.platform}」`)
      platform = found.id
      shown.platform = found.name
    }
    if (!link && !postId && !title) return result('没有链接、帖子 ID 或标题，找不到对应的发布')
    if (link.length > 2048) return result('链接太长')
    if (postId.length > 512) return result('帖子 ID 太长')

    const values: MetricValues = {}
    for (const metric of VALUE_FIELDS) {
      const raw = cell(metric)
      const count = parseCount(raw)
      if (count === 'rounded') return result(`「${raw}」是平台取整后的约数，请填准确的数字`)
      if (count === 'bad') return result(`「${raw}」不是数字`)
      if (count !== null) {
        values[metric] = count
        shown.values[metric] = count
      }
    }
    if (!Object.keys(values).length) return result('这一行没有数据')

    const when = parseWhen(shown.observed, now)
    if (when === 'bad') return result(`数据时间「${shown.observed}」看不懂，请写成 2026-12-08 或 2026-12-08 10:30`)
    if (when && when.getTime() > now.getTime() + 5 * 60_000) return result('数据时间不能晚于现在')

    return result(null, {
      line: index + 2,
      link: link || null,
      post_id: postId || null,
      platform,
      account: cell('account').slice(0, 80) || null,
      title: title.slice(0, 200) || null,
      observed_at: when ? when.toISOString() : null,
      values,
    })
  })
  return { titled: true, rows }
}
