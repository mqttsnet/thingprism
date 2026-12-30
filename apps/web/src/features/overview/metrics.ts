/**
 * Curated dashboard KPI metrics shared by Overview cards and the floating live metrics dock.
 * Kept intentionally small and focused so users can customize without option overload.
 */
export type DashboardMetricId = 'usable' | 'pools' | 'tokens' | 'minute' | 'proxies' | 'requests'
export type FloatingCorner = 'br' | 'bl' | 'tr' | 'tl'

export interface DashboardMetricMeta {
  id: DashboardMetricId
  icon: string
  tone: 'success' | 'primary' | 'info' | 'secondary'
  labelKey: string
  route: 'accounts' | 'pools' | 'usage' | 'proxies'
}

export const ALL_DASHBOARD_METRICS: readonly DashboardMetricMeta[] = [
  { id: 'usable', icon: 'users', tone: 'success', labelKey: 'overview.metrics.usable', route: 'accounts' },
  { id: 'pools', icon: 'pool', tone: 'primary', labelKey: 'overview.metrics.pools', route: 'pools' },
  { id: 'tokens', icon: 'chart', tone: 'info', labelKey: 'overview.metrics.tokens', route: 'usage' },
  { id: 'minute', icon: 'radar', tone: 'secondary', labelKey: 'overview.metrics.minute', route: 'usage' },
  { id: 'proxies', icon: 'globe', tone: 'success', labelKey: 'overview.metrics.proxies', route: 'proxies' },
  { id: 'requests', icon: 'gate', tone: 'primary', labelKey: 'overview.metrics.requests', route: 'usage' },
]

export const DEFAULT_OVERVIEW_METRICS: readonly DashboardMetricId[] = ['tokens', 'minute', 'requests', 'usable']
export const FLOATING_DASHBOARD_METRICS: readonly DashboardMetricMeta[] = ALL_DASHBOARD_METRICS.filter((m) => m.id !== 'minute')
export const DEFAULT_FLOATING_METRICS: readonly DashboardMetricId[] = ['usable', 'pools', 'tokens']
export const MAX_FLOATING_METRICS = 4

const VALID_IDS = new Set<string>(ALL_DASHBOARD_METRICS.map((m) => m.id))

/** Parse a persisted comma-separated metric list, falling back cleanly when empty or invalid. */
export function parseMetricList(
  raw: string,
  fallback: readonly DashboardMetricId[],
  max = ALL_DASHBOARD_METRICS.length,
  allowed: ReadonlySet<string> = VALID_IDS,
): DashboardMetricId[] {
  const seen = new Set<DashboardMetricId>()
  const out: DashboardMetricId[] = []
  for (const part of raw.split(',')) {
    const id = part.trim()
    if (!allowed.has(id)) continue
    const metric = id as DashboardMetricId
    if (seen.has(metric)) continue
    seen.add(metric)
    out.push(metric)
    if (out.length >= max) break
  }
  return out.length ? out : [...fallback]
}

export function serializeMetricList(list: readonly DashboardMetricId[]): string {
  return list.join(',')
}

/** Toggle a metric in a list while preserving at least one item and respecting `max`. */
export function toggleMetric(
  list: readonly DashboardMetricId[],
  id: DashboardMetricId,
  max = ALL_DASHBOARD_METRICS.length,
): DashboardMetricId[] {
  if (list.includes(id)) {
    if (list.length <= 1) return [...list]
    return list.filter((x) => x !== id)
  }
  if (list.length >= max) return [...list]
  return [...list, id]
}

/** Shift a metric up (-1) or down (+1) in display order. */
export function moveMetric(list: readonly DashboardMetricId[], id: DashboardMetricId, delta: -1 | 1): DashboardMetricId[] {
  const index = list.indexOf(id)
  if (index < 0) return [...list]
  const target = index + delta
  if (target < 0 || target >= list.length) return [...list]
  const next = [...list]
  ;[next[index], next[target]] = [next[target]!, next[index]!]
  return next
}

/** Move `fromId` to the position currently occupied by `toId`. */
export function reorderMetric(
  list: readonly DashboardMetricId[],
  fromId: DashboardMetricId,
  toId: DashboardMetricId,
): DashboardMetricId[] {
  if (fromId === toId) return [...list]
  const from = list.indexOf(fromId)
  const to = list.indexOf(toId)
  if (from < 0 || to < 0) return [...list]
  const next = [...list]
  const [moved] = next.splice(from, 1)
  next.splice(to, 0, moved!)
  return next
}

/** Snap a floating HUD center point to the nearest screen corner. */
export function nearestCorner(x: number, y: number, viewportWidth: number, viewportHeight: number): FloatingCorner {
  const left = x < viewportWidth / 2
  const top = y < viewportHeight / 2
  if (top) return left ? 'tl' : 'tr'
  return left ? 'bl' : 'br'
}
