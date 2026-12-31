import type { ToolkitItem } from './api'

export type ToolkitStatusFilter = 'all' | 'enabled' | 'disabled' | 'attention'

export interface ToolkitFilter {
  query: string
  status: ToolkitStatusFilter
  tool: string
}

export const NO_TOOLKIT_FILTER: ToolkitFilter = { query: '', status: 'all', tool: '' }

/** Whether an item needs user attention (error, login needed, config differs, or update available). */
export function needsToolkitAttention(item: Pick<ToolkitItem, 'status' | 'update_to'>): boolean {
  return item.status !== 'ok' || Boolean(item.update_to)
}

export function matchesToolkitFilter(item: ToolkitItem, filter: ToolkitFilter): boolean {
  if (filter.status === 'enabled' && item.enabled_for.length === 0) return false
  if (filter.status === 'disabled' && item.enabled_for.length > 0) return false
  if (filter.status === 'attention' && !needsToolkitAttention(item)) return false
  if (filter.tool && !item.enabled_for.includes(filter.tool)) return false
  const words = filter.query.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return true
  const haystack = [
    item.name,
    item.description,
    item.source.text,
    item.managed_by?.text ?? '',
    item.version ?? '',
    ...item.tools.map((tool) => tool.name),
  ]
    .join(' ')
    .toLowerCase()
  return words.every((word) => haystack.includes(word))
}

export interface ToolkitSummary {
  total: number
  enabled: number
  disabled: number
  attention: number
}

export function toolkitSummary(items: readonly ToolkitItem[]): ToolkitSummary {
  let enabled = 0
  let attention = 0
  for (const item of items) {
    if (item.enabled_for.length > 0) enabled += 1
    if (needsToolkitAttention(item)) attention += 1
  }
  return { total: items.length, enabled, disabled: items.length - enabled, attention }
}
