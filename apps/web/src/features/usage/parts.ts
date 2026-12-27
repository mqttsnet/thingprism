import { hue } from '@/app/theme'
import type { Share } from '@/shared/ui/StackMeter.vue'

import type { TokenCount, Usage, UsagePoint } from './api'

/**
 * What tokens are spent on. The four parts add up to the total; thinking is inside the output and is
 * only said beside it. Colours are those of the pools, by number, so they follow the theme.
 */
export const PARTS = [
  { key: 'input', color: hue(4) },
  { key: 'cache_read', color: `color-mix(in srgb, ${hue(4)} 52%, var(--tp-surface))` },
  { key: 'cache_write', color: hue(5) },
  { key: 'output', color: hue(0) },
] as const

export type Part = (typeof PARTS)[number]['key']

export function partShares(total: TokenCount, label: (part: Part) => string): Share[] {
  const all = Math.max(1, total.total)
  return PARTS.filter(({ key }) => total[key] > 0).map(({ key, color }) => ({ key, label: label(key), size: (total[key] / all) * 100, color }))
}

/** How much of what was sent came from the cache; null when nothing was sent. */
export function cachedPercent({ input, cache_read }: Pick<TokenCount, 'input' | 'cache_read'>): number | null {
  const sent = input + cache_read
  return sent ? Math.round((cache_read / sent) * 100) : null
}

export interface Column {
  key: string
  point: UsagePoint
  total: number
  /** Parts of the column from the bottom up; heights in percent of the highest column. */
  pieces: { provider: string; tokens: number; height: number; color: string }[]
}

/** Providers by what they used altogether: the largest has the first colour in every column. */
export function providersOf(series: Usage['series']): string[] {
  const sums = new Map<string, number>()
  for (const point of series) for (const [id, n] of Object.entries(point.by_provider)) sums.set(id, (sums.get(id) ?? 0) + n)
  return [...sums].filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]).map(([id]) => id)
}

export function columns(series: Usage['series'], providers: readonly string[]): Column[] {
  const totals = series.map((p) => providers.reduce((sum, id) => sum + (p.by_provider[id] ?? 0), 0))
  const highest = Math.max(1, ...totals)
  return series.map((point, i) => ({
    key: point.at,
    point,
    total: totals[i]!,
    pieces: providers.flatMap((provider, n) => {
      const tokens = point.by_provider[provider] ?? 0
      return tokens ? [{ provider, tokens, height: (tokens / highest) * 100, color: hue(n) }] : []
    }),
  }))
}
